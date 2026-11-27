"""Ruta de PRUEBAS para hablar con el cerebro desde http://localhost:8000/docs.

Solo se activa cuando APP_ENV=development. No es un canal real: muestra
también la clasificación y los datos técnicos, que el usuario final nunca ve.
"""

from functools import lru_cache

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.brain.assistant import Assistant
from app.brain.schemas import Channel, Classification, Site, StaffType

router = APIRouter(prefix="/dev", tags=["Pruebas (solo desarrollo)"])


@lru_cache
def get_assistant() -> Assistant:
    """Crea el cerebro una sola vez (carga instrucciones y documentos)."""
    return Assistant()


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000, examples=["¿Cuáles son los requisitos para retirar cesantías por compra de vivienda?"])
    channel: Channel = Channel.WEB
    staff_type: StaffType | None = None
    site: Site | None = None


class AskResponse(BaseModel):
    answer: str
    classification: Classification
    model: str | None
    latency_ms: int | None
    prompt_tokens: int | None
    completion_tokens: int | None
    cached_tokens: int | None = Field(description="Tokens de entrada leídos del caché (más baratos).")
    cache_write_tokens: int | None = Field(description="Tokens de entrada escritos en el caché en esta consulta.")
    cost_usd: float | None = Field(description="Costo de la consulta en USD, según OpenRouter.")
    errors: list[str]


@router.post("/ask", response_model=AskResponse)
def ask(body: AskRequest, assistant: Assistant = Depends(get_assistant)) -> AskResponse:
    """Hace una pregunta al cerebro y devuelve la respuesta con su clasificación."""
    reply = assistant.answer(body.question, body.channel, body.staff_type, body.site)
    return AskResponse(
        answer=reply.text,
        classification=reply.classification,
        model=reply.model,
        latency_ms=reply.latency_ms,
        prompt_tokens=reply.prompt_tokens,
        completion_tokens=reply.completion_tokens,
        cached_tokens=reply.cached_tokens,
        cache_write_tokens=reply.cache_write_tokens,
        cost_usd=reply.cost_usd,
        errors=reply.errors,
    )
