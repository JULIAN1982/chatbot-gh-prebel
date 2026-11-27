"""ÚNICO punto del proyecto que habla con el modelo de lenguaje.

Usa el formato de la API de OpenAI, que también aceptan OpenRouter,
OpenAI, Ollama (modelos locales) y otros. Por eso, cambiar de proveedor
o de modelo es solo cambiar LLM_BASE_URL, LLM_API_KEY y LLM_MODEL en el .env.
"""

import time
from dataclasses import dataclass

import openai

from app.config import Settings, get_settings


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

    def chat(self, messages: list[dict[str, str]]) -> LLMResult:
        """Envía la conversación al modelo y devuelve su respuesta.

        `messages` es una lista como:
            [{"role": "system", "content": "instrucciones..."},
             {"role": "user", "content": "pregunta del empleado"}]
        """
        start = time.perf_counter()
        try:
            response = self._client.chat.completions.create(
                model=self._settings.llm_model,
                messages=messages,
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

        if not response.choices or response.choices[0].message.content is None:
            raise LLMError("El modelo devolvió una respuesta vacía.")

        usage = response.usage
        return LLMResult(
            text=response.choices[0].message.content.strip(),
            model=response.model or self._settings.llm_model,
            latency_ms=latency_ms,
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
        )
