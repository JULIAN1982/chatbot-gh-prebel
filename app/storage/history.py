"""Memoria de conversación. Esta es la versión SQLite (un archivo: HISTORY_DB_PATH),
la que se usa por defecto. La versión SQL Server está en history_sqlserver.py
(HISTORY_BACKEND=sqlserver); las dos cumplen el mismo contrato (HistoryBackend).

Guarda, por usuario (identificado por su huella anónima, ver user_id.py):
- su perfil: tipo de personal, sede, fecha del primer contacto y de la última;
- sus últimos HISTORY_MAX_TURNS mensajes (pregunta y respuesta), para que el
  bot entienda preguntas de seguimiento como "¿y cuánto tiempo tarda?".

Quien no escribe durante HISTORY_RETENTION_DAYS días (30 por defecto) se borra
solo: conversación y perfil (ver la política de privacidad, /privacidad).

Las métricas NO van aquí: van a SQL Server (paso 8).
"""

import logging
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, Protocol

from app.brain.schemas import Site, StaffType

# Colombia no tiene horario de verano: siempre es UTC-5.
COLOMBIA_TZ = timezone(timedelta(hours=-5), "America/Bogota")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_key      TEXT PRIMARY KEY,
    staff_type    TEXT,
    site          TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_key   TEXT NOT NULL REFERENCES users(user_key) ON DELETE CASCADE,
    role       TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_key, id);
-- IDs de mensajes de WhatsApp ya atendidos (Meta a veces reenvía el mismo).
CREATE TABLE IF NOT EXISTS processed_messages (
    message_id   TEXT PRIMARY KEY,
    processed_at TEXT NOT NULL
);
"""

# Los IDs de mensajes procesados se guardan solo unos días.
PROCESSED_RETENTION_DAYS = 3
# El borrado de inactivos se revisa como máximo una vez por hora.
PURGE_EVERY_SECONDS = 3600

logger = logging.getLogger(__name__)

# Columnas agregadas en el paso 6 (se crean solas en bases de datos anteriores).
_NEW_USER_COLUMNS = {
    "pending_action": "TEXT",  # Pregunta abierta del bot: tipo de personal o sede.
    "pending_text": "TEXT",  # Mensaje del usuario que se responde al cerrarla.
    "staff_type_asked": "INTEGER NOT NULL DEFAULT 0",  # WhatsApp: se pregunta una sola vez.
}


def now_colombia() -> datetime:
    return datetime.now(COLOMBIA_TZ)


@dataclass
class UserProfile:
    user_key: str
    staff_type: StaffType | None
    site: Site | None
    first_seen_at: datetime
    last_seen_at: datetime
    pending_action: str | None = None
    pending_text: str | None = None
    staff_type_asked: bool = False


@dataclass
class Visit:
    """Resultado de registrar una interacción."""

    profile: UserProfile
    is_returning: bool | None  # es_recurrente para las métricas (None = no se pudo saber)


class HistoryUnavailable(Exception):
    """El historial no responde (por ejemplo, SQL Server caído). Solo se lanza
    cuando no se puede seguir sin él: al pedir borrar los datos."""


class HistoryBackend(Protocol):
    """Lo que el cerebro y los canales necesitan del historial, se guarde
    donde se guarde (SQLite o SQL Server)."""

    def register_visit(self, user_key: str, when: datetime | None = None) -> Visit: ...
    def get_profile(self, user_key: str) -> UserProfile | None: ...
    def set_pending(self, user_key: str, action: str | None, text: str | None = None) -> None: ...
    def mark_staff_type_asked(self, user_key: str) -> None: ...
    def update_profile(self, user_key: str, staff_type: StaffType | None = None, site: Site | None = None) -> None: ...
    def recent_messages(self, user_key: str) -> list[dict[str, str]]: ...
    def add_exchange(self, user_key: str, question: str, answer: str) -> None: ...
    def claim_message(self, message_id: str) -> bool: ...
    def purge_inactive(self, now: datetime | None = None) -> int: ...
    def delete_user(self, user_key: str) -> bool: ...


def is_returning_visitor(first_seen: datetime, when: datetime) -> bool:
    """Recurrente = su primer contacto fue en un día anterior (hora de Colombia)."""
    return first_seen.astimezone(COLOMBIA_TZ).date() < when.astimezone(COLOMBIA_TZ).date()


def drop_leading_answers(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """El historial debe empezar con una pregunta, no con una respuesta suelta."""
    while messages and messages[0]["role"] != "user":
        messages.pop(0)
    return messages


class HistoryStore:
    """Historial en SQLite (HISTORY_BACKEND=sqlite, el valor por defecto)."""

    available = True  # SQLite es un archivo local: siempre está disponible.

    def __init__(self, db_path: str | Path, max_messages: int = 6, retention_days: int = 30) -> None:
        """retention_days: días sin escribir tras los cuales se borra a la
        persona (conversación y perfil). 0 = no borrar automáticamente."""
        self._db_path = Path(db_path)
        self._max_messages = max_messages
        self._retention_days = retention_days
        self._last_purge = float("-inf")
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            existing = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
            for name, definition in _NEW_USER_COLUMNS.items():
                if name not in existing:
                    conn.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")
        self._purge_if_due()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # Una conexión por operación: es simple y segura con varios hilos.
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:  # Confirma los cambios al final o los deshace si hay error.
                yield conn
        finally:
            conn.close()

    # --- Perfil -------------------------------------------------------------

    def register_visit(self, user_key: str, when: datetime | None = None) -> Visit:
        """Anota una interacción y dice si la persona es recurrente.

        Recurrente = su primer contacto fue en un día anterior (hora de
        Colombia). Varias preguntas el mismo día cuentan como la misma visita.
        """
        when = when or now_colombia()
        self._purge_if_due(when)
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_key = ?", (user_key,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO users (user_key, first_seen_at, last_seen_at) VALUES (?, ?, ?)",
                    (user_key, when.isoformat(), when.isoformat()),
                )
                is_returning = False
            else:
                conn.execute(
                    "UPDATE users SET last_seen_at = ? WHERE user_key = ?",
                    (when.isoformat(), user_key),
                )
                is_returning = is_returning_visitor(datetime.fromisoformat(row["first_seen_at"]), when)
        profile = self.get_profile(user_key)
        assert profile is not None
        return Visit(profile=profile, is_returning=is_returning)

    def get_profile(self, user_key: str) -> UserProfile | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_key = ?", (user_key,)).fetchone()
        if row is None:
            return None
        return UserProfile(
            user_key=row["user_key"],
            staff_type=StaffType(row["staff_type"]) if row["staff_type"] else None,
            site=Site(row["site"]) if row["site"] else None,
            first_seen_at=datetime.fromisoformat(row["first_seen_at"]),
            last_seen_at=datetime.fromisoformat(row["last_seen_at"]),
            pending_action=row["pending_action"],
            pending_text=row["pending_text"],
            staff_type_asked=bool(row["staff_type_asked"]),
        )

    def set_pending(self, user_key: str, action: str | None, text: str | None = None) -> None:
        """Anota (o borra, con action=None) la pregunta que el bot dejó abierta."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET pending_action = ?, pending_text = ? WHERE user_key = ?",
                (action, text if action else None, user_key),
            )

    def mark_staff_type_asked(self, user_key: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE users SET staff_type_asked = 1 WHERE user_key = ?", (user_key,))

    def update_profile(
        self, user_key: str, staff_type: StaffType | None = None, site: Site | None = None
    ) -> None:
        """Guarda el tipo de personal y/o la sede (solo los que vengan)."""
        with self._connect() as conn:
            if staff_type is not None:
                conn.execute(
                    "UPDATE users SET staff_type = ? WHERE user_key = ?", (staff_type.value, user_key)
                )
            if site is not None:
                conn.execute("UPDATE users SET site = ? WHERE user_key = ?", (site.value, user_key))

    # --- Mensajes -----------------------------------------------------------

    def recent_messages(self, user_key: str) -> list[dict[str, str]]:
        """Últimos mensajes, del más antiguo al más reciente, listos para el modelo."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT role, content FROM messages WHERE user_key = ? ORDER BY id DESC LIMIT ?",
                (user_key, self._max_messages),
            ).fetchall()
        return drop_leading_answers([{"role": r["role"], "content": r["content"]} for r in reversed(rows)])

    def add_exchange(self, user_key: str, question: str, answer: str) -> None:
        """Guarda una pregunta con su respuesta y borra los mensajes más viejos."""
        stamp = now_colombia().isoformat()
        with self._connect() as conn:
            conn.executemany(
                "INSERT INTO messages (user_key, role, content, created_at) VALUES (?, ?, ?, ?)",
                [(user_key, "user", question, stamp), (user_key, "assistant", answer, stamp)],
            )
            conn.execute(
                """DELETE FROM messages WHERE user_key = ? AND id NOT IN (
                       SELECT id FROM messages WHERE user_key = ? ORDER BY id DESC LIMIT ?)""",
                (user_key, user_key, self._max_messages),
            )

    # --- Mensajes duplicados de WhatsApp ------------------------------------

    def claim_message(self, message_id: str) -> bool:
        """Anota el ID de un mensaje entrante. Devuelve True si es nuevo y
        False si ya se había recibido (duplicado: no se responde otra vez)."""
        now = now_colombia()
        cutoff = (now - timedelta(days=PROCESSED_RETENTION_DAYS)).isoformat()
        with self._connect() as conn:
            conn.execute("DELETE FROM processed_messages WHERE processed_at < ?", (cutoff,))
            inserted = conn.execute(
                "INSERT OR IGNORE INTO processed_messages (message_id, processed_at) VALUES (?, ?)",
                (message_id, now.isoformat()),
            ).rowcount
        return inserted == 1

    # --- Borrado automático por inactividad ---------------------------------

    def purge_inactive(self, now: datetime | None = None) -> int:
        """Borra a quienes no escriben hace más de retention_days días.
        Devuelve cuántas personas se borraron. Las métricas (anónimas) no se tocan."""
        if self._retention_days <= 0:
            return 0
        cutoff = ((now or now_colombia()) - timedelta(days=self._retention_days)).isoformat()
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM messages WHERE user_key IN (SELECT user_key FROM users WHERE last_seen_at < ?)",
                (cutoff,),
            )
            deleted = conn.execute("DELETE FROM users WHERE last_seen_at < ?", (cutoff,)).rowcount
        if deleted:
            logger.info("Borrado automático: %s persona(s) sin actividad en %s días.", deleted, self._retention_days)
        return deleted

    def _purge_if_due(self, now: datetime | None = None) -> None:
        if time.monotonic() - self._last_purge >= PURGE_EVERY_SECONDS:
            self._last_purge = time.monotonic()
            self.purge_inactive(now)

    # --- Borrado ("Salir y borrar mis datos") -------------------------------

    def delete_user(self, user_key: str) -> bool:
        """Borra el historial y el perfil. Devuelve True si había algo que borrar."""
        with self._connect() as conn:
            conn.execute("DELETE FROM messages WHERE user_key = ?", (user_key,))
            deleted = conn.execute("DELETE FROM users WHERE user_key = ?", (user_key,)).rowcount
        return deleted > 0
