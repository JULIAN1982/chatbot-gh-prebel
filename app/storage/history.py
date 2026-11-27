"""Memoria de conversación en SQLite (un archivo: HISTORY_DB_PATH).

Guarda, por usuario (identificado por su huella anónima, ver user_id.py):
- su perfil: tipo de personal, sede, fecha del primer contacto y de la última;
- sus últimos HISTORY_MAX_TURNS mensajes (pregunta y respuesta), para que el
  bot entienda preguntas de seguimiento como "¿y cuánto tiempo tarda?".

Las métricas NO van aquí: van a SQL Server (paso 8).
"""

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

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
"""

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
    is_returning: bool  # es_recurrente para las métricas


class HistoryStore:
    def __init__(self, db_path: str | Path, max_messages: int = 6) -> None:
        self._db_path = Path(db_path)
        self._max_messages = max_messages
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            existing = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
            for name, definition in _NEW_USER_COLUMNS.items():
                if name not in existing:
                    conn.execute(f"ALTER TABLE users ADD COLUMN {name} {definition}")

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
                first_day = datetime.fromisoformat(row["first_seen_at"]).astimezone(COLOMBIA_TZ).date()
                is_returning = first_day < when.astimezone(COLOMBIA_TZ).date()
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
        messages = [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]
        # El historial debe empezar con una pregunta, no con una respuesta suelta.
        while messages and messages[0]["role"] != "user":
            messages.pop(0)
        return messages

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

    # --- Borrado ("Salir y borrar mis datos") -------------------------------

    def delete_user(self, user_key: str) -> bool:
        """Borra el historial y el perfil. Devuelve True si había algo que borrar."""
        with self._connect() as conn:
            conn.execute("DELETE FROM messages WHERE user_key = ?", (user_key,))
            deleted = conn.execute("DELETE FROM users WHERE user_key = ?", (user_key,)).rowcount
        return deleted > 0
