"""Ruta de PRUEBAS para hablar con el cerebro desde http://localhost:8000/docs.

Solo se activa cuando APP_ENV=development. No es un canal real: muestra
también la clasificación y los datos técnicos, que el usuario final nunca ve.
"""

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.brain.assistant import Assistant
from app.brain.schemas import Channel, Classification, Site, StaffType
from app.config import get_settings
from app.storage.history import HistoryStore
from app.storage.metrics import MetricsRecorder
from app.storage.user_id import hash_user_id

router = APIRouter(prefix="/dev", tags=["Pruebas (solo desarrollo)"])


@lru_cache
def get_assistant() -> Assistant:
    """Crea el cerebro una sola vez (carga instrucciones, documentos e historial)."""
    settings = get_settings()
    history = HistoryStore(settings.history_db_file, settings.history_max_turns)
    return Assistant(
        history=history,
        user_id_salt=settings.user_id_salt.get_secret_value(),
        intranet_url=settings.intranet_url,
        metrics=MetricsRecorder.from_settings(settings),
    )


def _require_salt() -> str:
    salt = get_settings().user_id_salt.get_secret_value()
    if not salt:
        raise HTTPException(400, "Falta USER_ID_SALT en el .env (ver .env.example).")
    return salt


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000, examples=["¿Cuáles son los requisitos para retirar cesantías por compra de vivienda?"])
    channel: Channel = Channel.WEB
    staff_type: StaffType | None = None
    site: Site | None = None
    user_id: str | None = Field(
        default=None,
        max_length=100,
        description="Teléfono o ID de sesión de prueba. Si lo pones, el bot recuerda la conversación.",
        examples=["prueba-1"],
    )


class AskResponse(BaseModel):
    answer: str = Field(description="Respuesta ya formateada para el canal (sin el aviso).")
    notice: str | None = Field(description="Aviso de IA. Solo en respuestas redactadas por el modelo.")
    full_text: str = Field(description="Lo que recibiría el empleado por WhatsApp: respuesta + aviso.")
    classification: Classification
    model: str | None
    latency_ms: int | None
    prompt_tokens: int | None
    completion_tokens: int | None
    cached_tokens: int | None = Field(description="Tokens de entrada leídos del caché (más baratos).")
    cache_write_tokens: int | None = Field(description="Tokens de entrada escritos en el caché en esta consulta.")
    cost_usd: float | None = Field(description="Costo de la consulta en USD, según OpenRouter.")
    errors: list[str]
    user_key: str | None = Field(description="Huella anónima del usuario (lo que irá a telefono_id).")
    is_returning: bool | None = Field(description="es_recurrente: su primer contacto fue en un día anterior.")
    staff_type: StaffType | None = Field(description="Tipo de personal usado (enviado o recordado).")
    site: Site | None = Field(description="Sede usada (enviada o recordada).")
    history_messages: int = Field(description="Mensajes anteriores que se enviaron al modelo.")
    masked_question: str = Field(description="pregunta_enmascarada: la pregunta con cédulas y teléfonos ocultos.")
    handled_by: str = Field(description="Quién respondió: router (sin modelo) o model.")
    show_ai_notice: bool = Field(description="Si la respuesta lleva el aviso de IA.")
    quick_actions: list[str] = Field(description="Botones de acceso rápido (solo web).")
    total_ms: int | None = Field(description="tiempo_respuesta_ms: tiempo total de la interacción.")
    metrics_destination: str | None = Field(description="Dónde quedó la métrica: sql_server o archivo.")


@router.post("/ask", response_model=AskResponse)
def ask(body: AskRequest, assistant: Assistant = Depends(get_assistant)) -> AskResponse:
    """Hace una pregunta al cerebro y devuelve la respuesta con su clasificación."""
    if body.user_id:
        _require_salt()
    reply = assistant.answer(
        body.question, body.channel, body.staff_type, body.site, user_id=body.user_id
    )
    return AskResponse(
        answer=reply.text,
        notice=reply.notice,
        full_text=reply.full_text,
        classification=reply.classification,
        model=reply.model,
        latency_ms=reply.latency_ms,
        prompt_tokens=reply.prompt_tokens,
        completion_tokens=reply.completion_tokens,
        cached_tokens=reply.cached_tokens,
        cache_write_tokens=reply.cache_write_tokens,
        cost_usd=reply.cost_usd,
        errors=reply.errors,
        user_key=reply.user_key,
        is_returning=reply.is_returning,
        staff_type=reply.staff_type,
        site=reply.site,
        history_messages=reply.history_messages,
        masked_question=reply.masked_question,
        handled_by=reply.handled_by,
        show_ai_notice=reply.show_ai_notice,
        quick_actions=reply.quick_actions,
        total_ms=reply.total_ms,
        metrics_destination=reply.metrics_destination,
    )


@router.delete("/history/{user_id}")
def forget(user_id: str) -> dict[str, bool]:
    """Borra la conversación y el perfil de un usuario (como "Salir y borrar mis datos")."""
    settings = get_settings()
    store = HistoryStore(settings.history_db_file, settings.history_max_turns)
    return {"deleted": store.delete_user(hash_user_id(user_id, _require_salt()))}
