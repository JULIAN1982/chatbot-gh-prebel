"""Punto de entrada del backend Preb-IA.

Aquí se crea la aplicación FastAPI y se conectan las rutas de los canales.

Para arrancarla (con el entorno virtual activado):
    uvicorn app.main:app --reload

Luego abre http://localhost:8000 (chat web) o http://localhost:8000/docs (pruebas).
"""

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.channels import twilio_whatsapp, web, whatsapp
from app.config import get_settings

APP_VERSION = "0.4.0"
STATIC_DIR = Path(__file__).parent / "static"

settings = get_settings()
logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

web.warn_if_no_access_code(settings)  # "Chat web SIN código de acceso…" si WEB_ACCESS_CODE está vacío.

app = FastAPI(
    title="Preb-IA",
    description="Chatbot de Gestión Humana de Prebel S.A.S. BIC (prototipo).",
    version=APP_VERSION,
)

# Política de seguridad del chat web: solo carga archivos propios (sin CDN ni
# scripts externos). /docs usa archivos de internet, por eso se excluye.
_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
        response.headers["Content-Security-Policy"] = _CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


app.include_router(web.router)
app.include_router(whatsapp.router)
app.include_router(twilio_whatsapp.router)  # Apagado salvo TWILIO_ENABLED=true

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


@app.get("/privacidad", include_in_schema=False)
def privacy_policy() -> FileResponse:
    """Política de privacidad (Meta la exige para publicar la app de WhatsApp)."""
    return FileResponse(STATIC_DIR / "privacidad.html", media_type="text/html; charset=utf-8")


# Chat web Preb-IA (portada, acceso y chat). Va al final para no tapar las rutas de arriba.
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
