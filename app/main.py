"""Punto de entrada del backend Preb-IA.

Aquí se crea la aplicación FastAPI y se conectan las rutas de los canales.

Para arrancarla (con el entorno virtual activado):
    uvicorn app.main:app --reload
"""

import logging

from fastapi import FastAPI

from app.config import get_settings

APP_VERSION = "0.3.0"

settings = get_settings()
logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

app = FastAPI(
    title="Preb-IA",
    description="Chatbot de Gestión Humana de Prebel S.A.S. BIC (prototipo).",
    version=APP_VERSION,
)

# Ruta de pruebas del cerebro: solo en tu computador, nunca en producción.
if settings.app_env == "development":
    from app.channels import dev

    app.include_router(dev.router)


@app.get("/health", tags=["Sistema"])
def health() -> dict[str, str]:
    """Indica si el servidor está encendido.

    Sirve para comprobar rápidamente que la app corre (y más adelante,
    para que Docker sepa si el contenedor está sano).
    """
    return {"status": "ok", "version": APP_VERSION}
