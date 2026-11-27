"""Canal web Preb-IA: rutas que usa la página (app/static/).

Paso 9a:
    GET  /api/web/config   → datos para la portada (enlace de WhatsApp, opciones)
    POST /api/web/session  → valida el código de acceso (si hay) y entrega una sesión

La sesión es un identificador aleatorio firmado: el servidor puede comprobar
que lo emitió él sin guardarlo en ninguna parte. Ese identificador es el
"usuario" del chat web (su huella anónima va al historial y a las métricas).
"""

import hashlib
import hmac
import re
import secrets
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.brain.schemas import Site, StaffType
from app.config import Settings, get_settings

router = APIRouter(prefix="/api/web", tags=["Chat web"])

# Nombres visibles de las opciones del paso inicial.
STAFF_TYPE_LABELS = {
    StaffType.OPERATIVO: "Operativo",
    StaffType.IMPULSO_Y_MERCADO: "Impulso y mercado",
    StaffType.ADMINISTRATIVO: "Administrativo",
    StaffType.PRACTICANTE: "Practicante",
}
SITE_LABELS = {
    Site.PRODUCTORA: "Productora",
    Site.COMERCIAL: "Comercial",
    Site.RIONEGRO: "Rionegro",
    Site.FUERA_DE_SEDE: "Fuera de sede",
}

# Freno a quien intente adivinar el código: máximo de intentos fallidos por
# dirección IP en una ventana de tiempo.
MAX_FAILED_ATTEMPTS = 10
ATTEMPT_WINDOW_SECONDS = 15 * 60


class _AttemptLimiter:
    def __init__(self) -> None:
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        recent = [t for t in self._failures.get(key, []) if now - t < ATTEMPT_WINDOW_SECONDS]
        self._failures[key] = recent
        return recent

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key, time.monotonic())) >= MAX_FAILED_ATTEMPTS

    def fail(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._recent(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


limiter = _AttemptLimiter()


# --- Sesión firmada -------------------------------------------------------------

def _signature(session_id: str, salt: str) -> str:
    return hmac.new(salt.encode(), f"web-session:{session_id}".encode(), hashlib.sha256).hexdigest()[:32]


def issue_session_token(salt: str) -> str:
    session_id = secrets.token_hex(16)
    return f"{session_id}.{_signature(session_id, salt)}"


def verify_session_token(token: str, salt: str) -> str | None:
    """Devuelve el ID de sesión si el token es válido; si no, None."""
    if not token or not re.fullmatch(r"[0-9a-f]{32}\.[0-9a-f]{32}", token):
        return None
    session_id, signature = token.split(".")
    if not hmac.compare_digest(signature, _signature(session_id, salt)):
        return None
    return session_id


# --- Rutas ---------------------------------------------------------------------

class Option(BaseModel):
    value: str
    label: str


class WebConfig(BaseModel):
    whatsapp_url: str | None = Field(description="Enlace wa.me del bot, o null si no está configurado.")
    access_code_required: bool = Field(description="False si WEB_ACCESS_CODE está vacío: se entra sin código.")
    staff_types: list[Option]
    sites: list[Option]


@router.get("/config", response_model=WebConfig)
def web_config(settings: Settings = Depends(get_settings)) -> WebConfig:
    digits = re.sub(r"\D", "", settings.whatsapp_public_number)
    return WebConfig(
        whatsapp_url=f"https://wa.me/{digits}?text=Hola" if digits else None,
        access_code_required=bool(settings.web_access_code.get_secret_value()),
        staff_types=[Option(value=k.value, label=v) for k, v in STAFF_TYPE_LABELS.items()],
        sites=[Option(value=k.value, label=v) for k, v in SITE_LABELS.items()],
    )


class SessionRequest(BaseModel):
    access_code: str = Field(default="", max_length=100)


class SessionResponse(BaseModel):
    session_token: str


@router.post("/session", response_model=SessionResponse)
def create_session(
    body: SessionRequest, request: Request, settings: Settings = Depends(get_settings)
) -> SessionResponse:
    """Valida el código de acceso y entrega una sesión nueva.
    Si WEB_ACCESS_CODE está vacío, no se pide código."""
    expected = settings.web_access_code.get_secret_value()
    salt = settings.user_id_salt.get_secret_value()
    if not salt:
        raise HTTPException(503, "El chat web no está configurado (falta USER_ID_SALT).")
    if not expected:
        return SessionResponse(session_token=issue_session_token(salt))

    # Detrás de ngrok todas las visitas llegan desde 127.0.0.1; la IP real
    # viene en X-Forwarded-For.
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    client = forwarded or (request.client.host if request.client else "desconocido")
    if limiter.blocked(client):
        raise HTTPException(429, "Demasiados intentos. Espera unos minutos e inténtalo de nuevo.")

    # compare_digest compara sin revelar, por el tiempo de respuesta, cuántas letras acertó.
    if not hmac.compare_digest(body.access_code.strip().encode(), expected.encode()):
        limiter.fail(client)
        raise HTTPException(401, "El código de acceso no es correcto.")

    limiter.reset(client)
    return SessionResponse(session_token=issue_session_token(salt))
