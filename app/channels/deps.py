"""Piezas compartidas por los canales: un solo cerebro para todos."""

from functools import lru_cache

from app.brain.assistant import Assistant
from app.config import get_settings
from app.storage.history import HistoryBackend, HistoryStore
from app.storage.history_sqlserver import ResilientHistory, SqlServerHistoryStore
from app.storage.metrics import MetricsRecorder


@lru_cache
def get_assistant() -> Assistant:
    """Crea el cerebro una sola vez (instrucciones, documentos, historial y
    métricas) y lo comparten /dev, el chat web y, más adelante, WhatsApp."""
    settings = get_settings()
    return Assistant(
        history=get_history(),
        user_id_salt=settings.user_id_salt.get_secret_value(),
        intranet_url=settings.intranet_url,
        metrics=MetricsRecorder.from_settings(settings),
    )


@lru_cache
def get_history() -> HistoryBackend:
    """Historial según HISTORY_BACKEND: SQLite (por defecto) o SQL Server.
    En SQL Server va envuelto en ResilientHistory: si la base no responde,
    el bot sigue contestando sin memoria."""
    settings = get_settings()
    if settings.history_backend == "sqlserver":
        connect = MetricsRecorder.from_settings(settings).connection_factory
        store = SqlServerHistoryStore(connect, settings.history_max_turns, settings.history_retention_days)
        return ResilientHistory(store, name="SQL Server")
    return HistoryStore(
        settings.history_db_file, settings.history_max_turns, settings.history_retention_days
    )
