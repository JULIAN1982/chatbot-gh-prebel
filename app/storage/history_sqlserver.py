"""Historial de conversación en SQL Server (HISTORY_BACKEND=sqlserver).

Mismo comportamiento que la versión SQLite (history.py), guardado en la base
ChatbotGH, en el esquema "historial" (scripts/create_history_tables.sql),
separado de las métricas. Usa la misma conexión que las métricas (METRICS_DB_*).

ResilientHistory envuelve al historial: si SQL Server no responde, el bot
sigue contestando sin memoria (y lo anota en la terminal), en vez de fallar.
"""

import logging
import re
import threading
import time
from collections import OrderedDict
from datetime import datetime, timedelta
from typing import Any, Callable

from app.brain.schemas import Site, StaffType
from app.storage.history import (
    COLOMBIA_TZ,
    PROCESSED_RETENTION_DAYS,
    PURGE_EVERY_SECONDS,
    HistoryBackend,
    HistoryUnavailable,
    UserProfile,
    Visit,
    drop_leading_answers,
    is_returning_visitor,
    now_colombia,
)

logger = logging.getLogger(__name__)

DEFAULT_SCHEMA = "historial"


def _to_db(value: datetime) -> datetime:
    """SQL Server guarda la hora de Colombia sin zona (DATETIME2)."""
    return value.astimezone(COLOMBIA_TZ).replace(tzinfo=None)


def _from_db(value: datetime) -> datetime:
    return value.replace(tzinfo=COLOMBIA_TZ)


class SqlServerHistoryStore:
    """Historial en SQL Server. Cada operación abre su conexión (el driver
    ODBC las reutiliza por dentro) y la cierra al terminar."""

    available = True

    def __init__(
        self,
        connect: Callable[[], Any],
        max_messages: int = 6,
        retention_days: int = 30,
        schema: str = DEFAULT_SCHEMA,
    ) -> None:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", schema):
            raise ValueError(f"Nombre de esquema no válido: {schema!r}")
        self._connect = connect
        self._max_messages = max_messages
        self._retention_days = retention_days
        self._s = schema
        self._last_purge = float("-inf")

    # --- Utilidades ------------------------------------------------------------

    def _run(self, work: Callable[[Any], Any]) -> Any:
        """Ejecuta `work(cursor)` en una transacción y confirma al final."""
        connection = self._connect()
        try:
            cursor = connection.cursor()
            result = work(cursor)
            connection.commit()
            return result
        except Exception:
            try:
                connection.rollback()
            except Exception:  # noqa: BLE001 - la conexión ya puede estar rota.
                pass
            raise
        finally:
            connection.close()

    def _profile_from_row(self, row: Any) -> UserProfile:
        return UserProfile(
            user_key=row[0],
            staff_type=StaffType(row[1]) if row[1] else None,
            site=Site(row[2]) if row[2] else None,
            first_seen_at=_from_db(row[3]),
            last_seen_at=_from_db(row[4]),
            pending_action=row[5],
            pending_text=row[6],
            staff_type_asked=bool(row[7]),
        )

    def _select_profile(self, cursor: Any, user_key: str) -> UserProfile | None:
        cursor.execute(
            f"SELECT huella, tipo_personal, sede, primer_contacto, ultimo_contacto, pregunta_abierta, "
            f"texto_pendiente, tipo_personal_preguntado FROM {self._s}.usuarios WHERE huella = ?",
            user_key,
        )
        row = cursor.fetchone()
        return self._profile_from_row(row) if row else None

    # --- Perfil ------------------------------------------------------------------

    def register_visit(self, user_key: str, when: datetime | None = None) -> Visit:
        when = when or now_colombia()
        self._purge_if_due(when)

        def work(cursor: Any) -> Visit:
            # UPDLOCK/HOLDLOCK: si llegan dos mensajes a la vez, no se crea dos veces.
            cursor.execute(
                f"SELECT primer_contacto FROM {self._s}.usuarios WITH (UPDLOCK, HOLDLOCK) WHERE huella = ?",
                user_key,
            )
            row = cursor.fetchone()
            if row is None:
                cursor.execute(
                    f"INSERT INTO {self._s}.usuarios (huella, primer_contacto, ultimo_contacto) VALUES (?, ?, ?)",
                    user_key, _to_db(when), _to_db(when),
                )
                is_returning = False
            else:
                cursor.execute(
                    f"UPDATE {self._s}.usuarios SET ultimo_contacto = ? WHERE huella = ?", _to_db(when), user_key
                )
                is_returning = is_returning_visitor(_from_db(row[0]), when)
            profile = self._select_profile(cursor, user_key)
            assert profile is not None
            return Visit(profile=profile, is_returning=is_returning)

        return self._run(work)

    def get_profile(self, user_key: str) -> UserProfile | None:
        return self._run(lambda cursor: self._select_profile(cursor, user_key))

    def set_pending(self, user_key: str, action: str | None, text: str | None = None) -> None:
        self._run(lambda c: c.execute(
            f"UPDATE {self._s}.usuarios SET pregunta_abierta = ?, texto_pendiente = ? WHERE huella = ?",
            action, (text[:4000] if text else None) if action else None, user_key,
        ))

    def mark_staff_type_asked(self, user_key: str) -> None:
        self._run(lambda c: c.execute(
            f"UPDATE {self._s}.usuarios SET tipo_personal_preguntado = 1 WHERE huella = ?", user_key
        ))

    def update_profile(self, user_key: str, staff_type: StaffType | None = None, site: Site | None = None) -> None:
        def work(cursor: Any) -> None:
            if staff_type is not None:
                cursor.execute(f"UPDATE {self._s}.usuarios SET tipo_personal = ? WHERE huella = ?",
                               staff_type.value, user_key)
            if site is not None:
                cursor.execute(f"UPDATE {self._s}.usuarios SET sede = ? WHERE huella = ?", site.value, user_key)

        self._run(work)

    # --- Mensajes ------------------------------------------------------------------

    def recent_messages(self, user_key: str) -> list[dict[str, str]]:
        def work(cursor: Any) -> list:
            cursor.execute(
                f"SELECT TOP (?) rol, contenido FROM {self._s}.mensajes WHERE huella = ? ORDER BY id DESC",
                self._max_messages, user_key,
            )
            return cursor.fetchall()

        rows = self._run(work)
        return drop_leading_answers([{"role": r[0], "content": r[1]} for r in reversed(rows)])

    def add_exchange(self, user_key: str, question: str, answer: str) -> None:
        stamp = _to_db(now_colombia())

        def work(cursor: Any) -> None:
            insert = f"INSERT INTO {self._s}.mensajes (huella, rol, contenido, creado_en) VALUES (?, ?, ?, ?)"
            cursor.execute(insert, user_key, "user", question, stamp)
            cursor.execute(insert, user_key, "assistant", answer, stamp)
            # Solo se conservan los últimos max_messages.
            cursor.execute(
                f"DELETE FROM {self._s}.mensajes WHERE huella = ? AND id NOT IN ("
                f"SELECT TOP (?) id FROM {self._s}.mensajes WHERE huella = ? ORDER BY id DESC)",
                user_key, self._max_messages, user_key,
            )

        self._run(work)

    # --- Mensajes duplicados de WhatsApp ----------------------------------------------

    def claim_message(self, message_id: str) -> bool:
        now = now_colombia()

        def work(cursor: Any) -> bool:
            cursor.execute(f"DELETE FROM {self._s}.mensajes_procesados WHERE procesado_en < ?",
                           _to_db(now - timedelta(days=PROCESSED_RETENTION_DAYS)))
            cursor.execute(
                f"INSERT INTO {self._s}.mensajes_procesados (id_mensaje, procesado_en) "
                f"SELECT ?, ? WHERE NOT EXISTS (SELECT 1 FROM {self._s}.mensajes_procesados "
                f"WITH (UPDLOCK, HOLDLOCK) WHERE id_mensaje = ?)",
                message_id, _to_db(now), message_id,
            )
            return cursor.rowcount == 1

        return self._run(work)

    # --- Borrado --------------------------------------------------------------------------

    def purge_inactive(self, now: datetime | None = None) -> int:
        if self._retention_days <= 0:
            return 0
        cutoff = _to_db((now or now_colombia()) - timedelta(days=self._retention_days))

        def work(cursor: Any) -> int:
            # Los mensajes se borran en cascada (ON DELETE CASCADE).
            cursor.execute(f"DELETE FROM {self._s}.usuarios WHERE ultimo_contacto < ?", cutoff)
            return cursor.rowcount

        deleted = self._run(work)
        if deleted:
            logger.info("Borrado automático: %s persona(s) sin actividad en %s días.", deleted, self._retention_days)
        return deleted

    def _purge_if_due(self, now: datetime | None = None) -> None:
        if time.monotonic() - self._last_purge >= PURGE_EVERY_SECONDS:
            self._last_purge = time.monotonic()
            self.purge_inactive(now)

    def delete_user(self, user_key: str) -> bool:
        def work(cursor: Any) -> bool:
            cursor.execute(f"DELETE FROM {self._s}.usuarios WHERE huella = ?", user_key)
            return cursor.rowcount > 0

        return self._run(work)


# --- Si SQL Server no responde: seguir sin memoria ----------------------------------------

RETRY_AFTER_SECONDS = 60
_MEMORY_DEDUPE_SIZE = 5000


class ResilientHistory:
    """Envuelve el historial. Si falla, el bot sigue sin memoria:

    - no recuerda la conversación ni el perfil (es_recurrente queda vacío);
    - los duplicados de WhatsApp se detectan con una lista en memoria;
    - borrar datos lanza HistoryUnavailable (nunca se finge un borrado).

    Tras un fallo no reintenta durante RETRY_AFTER_SECONDS, para no hacer
    esperar a cada empleado el tiempo de conexión.
    """

    def __init__(self, inner: HistoryBackend, name: str = "SQL Server") -> None:
        self._inner = inner
        self._name = name
        self._paused_until = 0.0
        self._seen: OrderedDict[str, None] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return time.monotonic() >= self._paused_until

    def _call(self, method: str, fallback: Any, *args: Any, **kwargs: Any) -> Any:
        if not self.available:
            return fallback() if callable(fallback) else fallback
        try:
            return getattr(self._inner, method)(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - cualquier fallo de la base.
            self._paused_until = time.monotonic() + RETRY_AFTER_SECONDS
            logger.warning(
                "Historial no disponible (%s): %s. Se responde sin memoria; nuevo intento en %s s.",
                self._name, str(exc)[:200], RETRY_AFTER_SECONDS,
            )
            return fallback() if callable(fallback) else fallback

    # --- Operaciones -----------------------------------------------------------------

    def register_visit(self, user_key: str, when: datetime | None = None) -> Visit:
        def without_memory() -> Visit:
            now = when or now_colombia()
            # staff_type_asked=True: sin memoria no se pregunta el tipo de personal
            # (no se podría recordar la respuesta).
            profile = UserProfile(user_key, None, None, now, now, staff_type_asked=True)
            return Visit(profile=profile, is_returning=None)

        return self._call("register_visit", without_memory, user_key, when)

    def get_profile(self, user_key: str) -> UserProfile | None:
        return self._call("get_profile", None, user_key)

    def set_pending(self, user_key: str, action: str | None, text: str | None = None) -> None:
        self._call("set_pending", None, user_key, action, text)

    def mark_staff_type_asked(self, user_key: str) -> None:
        self._call("mark_staff_type_asked", None, user_key)

    def update_profile(self, user_key: str, staff_type: StaffType | None = None, site: Site | None = None) -> None:
        self._call("update_profile", None, user_key, staff_type, site)

    def recent_messages(self, user_key: str) -> list[dict[str, str]]:
        return self._call("recent_messages", list, user_key)

    def add_exchange(self, user_key: str, question: str, answer: str) -> None:
        self._call("add_exchange", None, user_key, question, answer)

    def claim_message(self, message_id: str) -> bool:
        # La lista en memoria se lleva siempre: si la base cae, igual sirve.
        with self._lock:
            seen_in_memory = message_id in self._seen
            self._seen[message_id] = None
            while len(self._seen) > _MEMORY_DEDUPE_SIZE:
                self._seen.popitem(last=False)
        return self._call("claim_message", lambda: not seen_in_memory, message_id)

    def purge_inactive(self, now: datetime | None = None) -> int:
        return self._call("purge_inactive", 0, now)

    def delete_user(self, user_key: str) -> bool:
        def cannot_delete() -> bool:
            raise HistoryUnavailable(f"El historial ({self._name}) no está disponible para borrar datos.")

        return self._call_or_raise("delete_user", cannot_delete, user_key)

    def _call_or_raise(self, method: str, on_failure: Callable[[], Any], *args: Any) -> Any:
        if not self.available:
            return on_failure()
        try:
            return getattr(self._inner, method)(*args)
        except Exception as exc:  # noqa: BLE001
            self._paused_until = time.monotonic() + RETRY_AFTER_SECONDS
            logger.warning("Historial no disponible (%s) al borrar datos: %s", self._name, str(exc)[:200])
            return on_failure()
