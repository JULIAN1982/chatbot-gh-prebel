"""Piezas compartidas por los canales: un solo cerebro para todos."""

from functools import lru_cache

from app.brain.assistant import Assistant
from app.config import get_settings
from app.storage.history import HistoryStore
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
def get_history() -> HistoryStore:
    settings = get_settings()
    return HistoryStore(
        settings.history_db_file, settings.history_max_turns, settings.history_retention_days
    )
