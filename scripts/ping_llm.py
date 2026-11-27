"""Prueba rápida de conexión con el modelo de lenguaje (paso 2).

Uso (con el entorno virtual activado, desde la carpeta del proyecto):
    python -m scripts.ping_llm
"""

import sys

from pydantic import ValidationError

from app.brain.llm_client import LLMClient, LLMError
from app.config import get_settings


def main() -> int:
    try:
        settings = get_settings()
    except ValidationError as exc:
        missing = ", ".join(str(err["loc"][0]).upper() for err in exc.errors())
        print(f"❌ Falta configurar en el archivo .env: {missing}")
        print("   Copia .env.example como .env y completa esos valores.")
        return 1

    print(f"Proveedor: {settings.llm_base_url}")
    print(f"Modelo:    {settings.llm_model}")
    print("Enviando un saludo de prueba...\n")

    client = LLMClient(settings)
    try:
        result = client.chat(
            [
                {"role": "system", "content": "Responde en español, en una sola frase corta."},
                {"role": "user", "content": "Hola, ¿me escuchas? Preséntate en una frase."},
            ]
        )
    except LLMError as exc:
        print(f"❌ {exc}")
        return 1

    print(f"✅ Respuesta del modelo: {result.text}")
    print(f"   Modelo que respondió: {result.model}")
    print(f"   Tiempo de respuesta:  {result.latency_ms} ms")
    print(f"   Tokens usados:        {result.prompt_tokens} de entrada, "
          f"{result.completion_tokens} de salida")
    return 0


if __name__ == "__main__":
    sys.exit(main())
