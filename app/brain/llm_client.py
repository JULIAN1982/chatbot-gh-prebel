"""ÚNICO punto del proyecto que habla con el modelo de lenguaje.

Usa el formato de la API de OpenAI, que también aceptan OpenRouter,
OpenAI, Ollama (modelos locales) y otros. Por eso, cambiar de proveedor
o de modelo es solo cambiar LLM_BASE_URL, LLM_API_KEY y LLM_MODEL en el .env.

Caché de prompt (LLM_PROMPT_CACHE=true):
    El system prompt (instrucciones + 4 documentos) es igual en todas las
    consultas. Con caché, el proveedor lo guarda unos minutos y lo cobra
    mucho más barato (y responde más rápido) en las consultas siguientes.
    - Anthropic (Claude) y Google Gemini necesitan una marca explícita
      ("cache_control"), que este archivo agrega automáticamente.
    - OpenAI, DeepSeek y otros cachean solos, sin marca.
    - Algunos modelos (por ejemplo Gemma en OpenRouter) no tienen caché.
"""

import time
from dataclasses import dataclass
from typing import Any

import openai

from app.config import Settings, get_settings

# Modelos que requieren la marca explícita "cache_control" (prefijos de OpenRouter).
_EXPLICIT_CACHE_PREFIXES = ("anthropic/", "google/gemini")

# Motivos de fin que indican que la respuesta se cortó por límite de tokens.
# "length" es el estándar (OpenAI/OpenRouter); "max_tokens" es el nombre de Anthropic.
_TRUNCATION_REASONS = frozenset({"length", "max_tokens"})


class LLMError(Exception):
    """Error al consultar el modelo, con un mensaje entendible en español."""


@dataclass
class LLMResult:
    """Respuesta del modelo más datos útiles para las métricas."""

    text: str
    model: str
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    # Tokens de entrada que salieron del caché (más baratos).
    cached_tokens: int | None = None
    # Tokens de entrada que se escribieron en el caché en esta consulta.
    cache_write_tokens: int | None = None
    # Costo de la consulta en USD (OpenRouter lo informa; otros proveedores no).
    cost_usd: float | None = None
    # Por qué terminó la respuesta: "stop" (normal) o "length" (se cortó).
    finish_reason: str | None = None

    @property
    def truncated(self) -> bool:
        """True si la respuesta se cortó por llegar a LLM_MAX_TOKENS."""
        return self.finish_reason in _TRUNCATION_REASONS


def needs_explicit_cache_mark(model: str) -> bool:
    return model.lower().startswith(_EXPLICIT_CACHE_PREFIXES)


def prepare_messages(
    messages: list[dict[str, Any]], model: str, use_cache: bool
) -> list[dict[str, Any]]:
    """Agrega la marca de caché al system prompt si el modelo la necesita.

    El system prompt pasa de texto simple a un bloque con "cache_control".
    Los demás mensajes (que cambian en cada consulta) no se cachean.
    """
    if not use_cache or not needs_explicit_cache_mark(model):
        return messages

    prepared = []
    for message in messages:
        if message.get("role") == "system" and isinstance(message.get("content"), str):
            message = {
                "role": "system",
                "content": [
                    {
                        "type": "text",
                        "text": message["content"],
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
            }
        prepared.append(message)
    return prepared


def _field(obj: Any, name: str) -> Any:
    """Lee un campo de la respuesta, venga como atributo, extra o diccionario."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(name)
    value = getattr(obj, name, None)
    if value is None:
        extra = getattr(obj, "model_extra", None) or {}
        value = extra.get(name)
    return value


def extract_usage(usage: Any) -> dict[str, Any]:
    """Saca de la respuesta los tokens, los tokens de caché y el costo."""
    details = _field(usage, "prompt_tokens_details")
    cost = _field(usage, "cost")
    return {
        "prompt_tokens": _field(usage, "prompt_tokens"),
        "completion_tokens": _field(usage, "completion_tokens"),
        "cached_tokens": _field(details, "cached_tokens"),
        "cache_write_tokens": _field(details, "cache_write_tokens"),
        "cost_usd": float(cost) if cost is not None else None,
    }


class LLMClient:
    """Cliente del modelo de lenguaje configurado en el .env."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._client = openai.OpenAI(
            base_url=self._settings.llm_base_url,
            api_key=self._settings.llm_api_key.get_secret_value(),
            timeout=self._settings.llm_timeout_seconds,
            # Reintenta solo si el proveedor está saturado o falla la red.
            max_retries=2,
            # Nombre de la app en el panel de OpenRouter (otros proveedores lo ignoran).
            default_headers={"X-Title": "Preb-IA"},
        )

    @property
    def model(self) -> str:
        return self._settings.llm_model

    def chat(self, messages: list[dict[str, Any]]) -> LLMResult:
        """Envía la conversación al modelo y devuelve su respuesta.

        `messages` es una lista como:
            [{"role": "system", "content": "instrucciones..."},
             {"role": "user", "content": "pregunta del empleado"}]
        """
        prepared = prepare_messages(
            messages, self._settings.llm_model, self._settings.llm_prompt_cache
        )
        start = time.perf_counter()
        try:
            response = self._client.chat.completions.create(
                model=self._settings.llm_model,
                messages=prepared,
                temperature=self._settings.llm_temperature,
                max_tokens=self._settings.llm_max_tokens,
            )
        except openai.AuthenticationError as exc:
            raise LLMError("La clave del modelo (LLM_API_KEY) no es válida.") from exc
        except openai.NotFoundError as exc:
            raise LLMError(
                f"El modelo '{self._settings.llm_model}' no existe o no está disponible."
            ) from exc
        except openai.RateLimitError as exc:
            raise LLMError(
                "Se alcanzó el límite de uso del modelo. Espera un momento o cambia de modelo."
            ) from exc
        except openai.APITimeoutError as exc:
            raise LLMError("El modelo tardó demasiado en responder.") from exc
        except openai.APIConnectionError as exc:
            raise LLMError("No hay conexión con el proveedor del modelo.") from exc
        except openai.APIError as exc:
            raise LLMError(f"El proveedor del modelo devolvió un error: {exc}") from exc

        latency_ms = int((time.perf_counter() - start) * 1000)

        if not response.choices:
            raise LLMError("El modelo devolvió una respuesta vacía.")

        choice = response.choices[0]
        finish_reason = finish_reason_of(choice)
        content = choice.message.content
        if content is None and finish_reason not in _TRUNCATION_REASONS:
            raise LLMError("El modelo devolvió una respuesta vacía.")

        return LLMResult(
            text=(content or "").strip(),
            model=response.model or self._settings.llm_model,
            latency_ms=latency_ms,
            finish_reason=finish_reason,
            **extract_usage(response.usage),
        )


def finish_reason_of(choice: Any) -> str | None:
    """Motivo de fin de la respuesta. Si el estándar no indica corte, revisa
    también el motivo original del proveedor (OpenRouter: native_finish_reason)."""
    reason = _field(choice, "finish_reason")
    native = _field(choice, "native_finish_reason")
    if reason not in _TRUNCATION_REASONS and native in _TRUNCATION_REASONS:
        return native
    return reason
