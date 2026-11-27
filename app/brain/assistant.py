"""Orquestador del cerebro: recibe una pregunta y devuelve la respuesta
y su clasificación.

Flujo actual (paso 5):
    perfil e historial (SQLite) → pregunta + contexto → modelo
    → separar respuesta y bloque de clasificación → guardar en el historial

En pasos siguientes se agregan: enrutador, formato por canal, aviso final
y métricas.
"""

import json
import logging
import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from app.brain.knowledge import build_system_prompt
from app.brain.llm_client import LLMClient, LLMError, LLMResult
from app.brain.messages import NOT_AVAILABLE_MESSAGE, TECHNICAL_ERROR_MESSAGE
from app.brain.schemas import Category, Channel, Classification, Route, Site, StaffType
from app.storage.history import HistoryStore
from app.storage.user_id import hash_user_id

logger = logging.getLogger(__name__)

# Bloque <clasificacion>{...}</clasificacion> al final de la salida del modelo.
_CLASSIFICATION_RE = re.compile(
    r"<clasificacion>\s*(?P<json>.*?)\s*</clasificacion>", re.DOTALL | re.IGNORECASE
)
# Por si el modelo envuelve el JSON en ```json ... ```.
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
# Línea "Fuente: ..." que el modelo podría copiar del ejemplo 1 del prompt.
_SOURCE_LINE_RE = re.compile(r"^\s*\**fuente\**\s*:.*$", re.IGNORECASE | re.MULTILINE)


@dataclass
class ParsedOutput:
    text: str
    classification: Classification | None
    error: str | None = None


@dataclass
class AssistantReply:
    """Lo que el cerebro entrega al canal (y, más adelante, a las métricas)."""

    text: str
    classification: Classification
    model: str | None = None
    latency_ms: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cached_tokens: int | None = None
    cache_write_tokens: int | None = None
    cost_usd: float | None = None
    errors: list[str] = field(default_factory=list)
    # Datos de la persona (para las métricas). Vacíos si no hay memoria.
    user_key: str | None = None  # Huella anónima → telefono_id
    is_returning: bool | None = None  # → es_recurrente
    staff_type: StaffType | None = None
    site: Site | None = None
    history_messages: int = 0  # Mensajes anteriores enviados al modelo


def build_user_message(
    question: str,
    channel: Channel,
    staff_type: StaffType | None = None,
    site: Site | None = None,
) -> str:
    """Antepone el bloque [Contexto] que describe prompts/formato_salida.md."""
    context = (
        "[Contexto]\n"
        f"canal: {channel.value}\n"
        f"tipo_personal: {staff_type.value if staff_type else 'no indicado'}\n"
        f"sede: {site.value if site else 'no indicada'}\n"
        "[/Contexto]"
    )
    return f"{context}\n\n{question.strip()}"


def parse_model_output(raw: str) -> ParsedOutput:
    """Separa la respuesta visible del bloque JSON de clasificación."""
    matches = list(_CLASSIFICATION_RE.finditer(raw))
    if not matches:
        return ParsedOutput(_clean_text(raw), None, "el modelo no devolvió bloque de clasificación")

    # Se usa el último bloque; todo lo anterior a él es la respuesta.
    last = matches[-1]
    text = _clean_text(_CLASSIFICATION_RE.sub("", raw[: last.start()]) + raw[last.end():])
    json_text = _CODE_FENCE_RE.sub("", last.group("json")).strip()

    try:
        data = json.loads(json_text)
        classification = Classification.model_validate(data)
    except json.JSONDecodeError:
        return ParsedOutput(text, None, "el bloque de clasificación no es JSON válido")
    except ValidationError as exc:
        fields = ", ".join(str(err["loc"][0]) for err in exc.errors() if err["loc"])
        return ParsedOutput(text, None, f"clasificación con valores inválidos: {fields}")

    return ParsedOutput(text, classification)


def _clean_text(text: str) -> str:
    text = _SOURCE_LINE_RE.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _is_not_available(text: str) -> bool:
    return NOT_AVAILABLE_MESSAGE.lower().rstrip(".") in text.lower()


def _fallback_classification(text: str, reason: str) -> Classification:
    """Clasificación que pone el código cuando la del modelo falta o es inválida."""
    if _is_not_available(text):
        return Classification(
            categoria_consulta=Category.FUERA_DE_ALCANCE,
            tema_especifico="sin clasificar",
            ruta_tomada=Route.NO_DISPONIBLE,
            motivo_o_brecha=reason,
        )
    return Classification(
        categoria_consulta=Category.FUERA_DE_ALCANCE,
        tema_especifico="sin clasificar",
        ruta_tomada=Route.AUTOSERVICIO_KB,
        motivo_o_brecha=reason,
    )


def _enforce_rules(text: str, classification: Classification) -> tuple[str, Classification]:
    """Reglas que el código garantiza aunque el modelo se equivoque."""
    # Regla de oro: si no hay información, se usa el mensaje oficial EXACTO
    # (sin apertura ni cierre), como en el ejemplo 2 del prompt.
    if classification.ruta_tomada == Route.NO_DISPONIBLE or _is_not_available(text):
        text = NOT_AVAILABLE_MESSAGE
        classification = classification.model_copy(
            update={"ruta_tomada": Route.NO_DISPONIBLE, "requirio_escalamiento": False, "fuente": ""}
        )

    # requirio_escalamiento es true si y solo si la ruta es escalado_gh.
    should_escalate = classification.ruta_tomada == Route.ESCALADO_GH
    if classification.requirio_escalamiento != should_escalate:
        classification = classification.model_copy(
            update={"requirio_escalamiento": should_escalate}
        )

    # Los valores del menú solo los asigna el enrutador, nunca el modelo.
    if classification.categoria_consulta == Category.MENU_SALUDO or classification.ruta_tomada == Route.MENU:
        classification = classification.model_copy(
            update={"categoria_consulta": Category.FUERA_DE_ALCANCE, "ruta_tomada": Route.AUTOSERVICIO_KB}
        )
    return text, classification


def _technical_failure(
    reason: str, error: str, model: str | None = None, result: LLMResult | None = None
) -> AssistantReply:
    """Respuesta cuando el modelo falla o se corta: mensaje de error aprobado,
    clasificación puesta por el código y el error anotado para las métricas."""
    return AssistantReply(
        text=TECHNICAL_ERROR_MESSAGE,
        classification=Classification(
            categoria_consulta=Category.FUERA_DE_ALCANCE,
            tema_especifico="error técnico",
            ruta_tomada=Route.NO_DISPONIBLE,
            motivo_o_brecha=reason,
        ),
        model=result.model if result else model,
        latency_ms=result.latency_ms if result else None,
        prompt_tokens=result.prompt_tokens if result else None,
        completion_tokens=result.completion_tokens if result else None,
        cached_tokens=result.cached_tokens if result else None,
        cache_write_tokens=result.cache_write_tokens if result else None,
        cost_usd=result.cost_usd if result else None,
        errors=[error],
    )


class Assistant:
    """Cerebro compartido por WhatsApp y el chat web."""

    def __init__(
        self,
        llm: LLMClient | None = None,
        history: HistoryStore | None = None,
        user_id_salt: str = "",
    ) -> None:
        self._llm = llm or LLMClient()
        self._system_prompt = build_system_prompt()
        self._history = history  # Sin historial, cada pregunta es independiente.
        self._salt = user_id_salt

    def answer(
        self,
        question: str,
        channel: Channel,
        staff_type: StaffType | None = None,
        site: Site | None = None,
        *,
        user_id: str | None = None,
    ) -> AssistantReply:
        """Responde una pregunta.

        user_id: teléfono (WhatsApp) o ID de sesión (web). Si viene y hay
        historial, se recuerdan la conversación, el tipo de personal y la sede.
        Si staff_type o site no vienen, se usan los guardados.
        """
        user_key = None
        is_returning = None
        past: list[dict[str, str]] = []
        if self._history is not None and user_id:
            user_key = hash_user_id(user_id, self._salt)
            visit = self._history.register_visit(user_key)
            is_returning = visit.is_returning
            if staff_type or site:
                self._history.update_profile(user_key, staff_type, site)
            staff_type = staff_type or visit.profile.staff_type
            site = site or visit.profile.site
            past = self._history.recent_messages(user_key)

        reply, ok = self._ask_model(question, channel, staff_type, site, past)

        # Solo se recuerdan las respuestas reales, no los mensajes de error.
        if ok and user_key and self._history is not None:
            self._history.add_exchange(user_key, question.strip(), reply.text)

        reply.user_key = user_key
        reply.is_returning = is_returning
        reply.staff_type = staff_type
        reply.site = site
        reply.history_messages = len(past)
        return reply

    def _ask_model(
        self,
        question: str,
        channel: Channel,
        staff_type: StaffType | None,
        site: Site | None,
        past: list[dict[str, str]],
    ) -> tuple[AssistantReply, bool]:
        """Llama al modelo. Devuelve la respuesta y si fue exitosa."""
        # Orden pensado para el caché: lo fijo (instrucciones + documentos)
        # primero; el historial y la pregunta con su contexto, al final.
        messages = [
            {"role": "system", "content": self._system_prompt},
            *past,
            {"role": "user", "content": build_user_message(question, channel, staff_type, site)},
        ]

        try:
            result = self._llm.chat(messages)
        except LLMError as exc:
            logger.error("Fallo al consultar el modelo: %s", exc)
            return _technical_failure("fallo del modelo", str(exc), model=self._llm.model), False

        # Nunca se envía al empleado un texto cortado a la mitad.
        if result.truncated:
            logger.warning(
                "Respuesta cortada por límite de tokens (%s tokens de salida). Subir LLM_MAX_TOKENS.",
                result.completion_tokens,
            )
            return _technical_failure(
                "respuesta cortada por límite de tokens",
                f"respuesta cortada por límite de tokens (finish_reason={result.finish_reason}, "
                f"{result.completion_tokens} tokens de salida); subir LLM_MAX_TOKENS",
                result=result,
            ), False

        parsed = parse_model_output(result.text)
        errors = [parsed.error] if parsed.error else []
        classification = parsed.classification or _fallback_classification(parsed.text, parsed.error or "")
        text, classification = _enforce_rules(parsed.text, classification)

        ok = bool(text)
        if not ok:
            errors.append("el modelo devolvió solo la clasificación, sin respuesta")
            text = TECHNICAL_ERROR_MESSAGE

        reply = AssistantReply(
            text=text,
            classification=classification,
            model=result.model,
            latency_ms=result.latency_ms,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cached_tokens=result.cached_tokens,
            cache_write_tokens=result.cache_write_tokens,
            cost_usd=result.cost_usd,
            errors=errors,
        )
        return reply, ok
