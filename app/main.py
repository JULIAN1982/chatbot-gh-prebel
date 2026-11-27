"""Punto de entrada del backend Preb-IA.

Aquí se crea la aplicación FastAPI. En los próximos pasos se conectarán
las rutas de los canales (WhatsApp y chat web).

Para arrancarla (con el entorno virtual activado):
    uvicorn app.main:app --reload
"""

from fastapi import FastAPI

APP_VERSION = "0.1.0"

app = FastAPI(
    title="Preb-IA",
    description="Chatbot de Gestión Humana de Prebel S.A.S. BIC (prototipo).",
    version=APP_VERSION,
)


@app.get("/health", tags=["Sistema"])
def health() -> dict[str, str]:
    """Indica si el servidor está encendido.

    Sirve para comprobar rápidamente que la app corre (y más adelante,
    para que Docker sepa si el contenedor está sano).
    """
    return {"status": "ok", "version": APP_VERSION}
