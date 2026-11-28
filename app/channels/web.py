"""Canal web Preb-IA: rutas que usa la página (app/static/).

    GET  /api/web/config   → datos para la portada y el chat (opciones, bienvenida)
    POST /api/web/session  → valida el código de acceso (si hay) y entrega una sesión
    POST /api/web/chat     → envía un mensaje al cerebro (requiere la sesión)
    POST /api/web/forget   → "Salir y borrar mis datos" (requiere la sesión)

La sesión es un identificador aleatorio firmado: el servidor puede comprobar
que lo emitió él sin guardarlo en ninguna parte. Ese identificador es el
"usuario" del chat web (su huella anónima va al historial y a las métricas).
"""

import hashlib
import hmac
import logging
import re
import secrets
import threading
import time

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.brain import messages as msg
from app.brain.assistant import Assistant
from app.brain.knowledge import KNOWLEDGE_FILES
from app.brain.schemas import Category, Channel, Site, StaffType
from app.channels.deps import get_assistant, get_history
from app.config import Settings, get_settings
from app.storage.history import HistoryBackend, HistoryUnavailable
from app.storage.user_id import hash_user_id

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

# Etiqueta de categoría que se muestra en cada respuesta (el menú no lleva).
CATEGORY_LABELS = {
    Category.VINCULACION_Y_NOMINA: "Vinculación y nómina",
    Category.CREDITOS_Y_CONDICIONES: "Créditos",
    Category.AUXILIOS_Y_BENEFICIOS: "Auxilios y beneficios",
    Category.GLOSARIO_BP: "Business Partner y conceptos",
    Category.INTRANET_DATOS_SENSIBLES: "Datos personales",
    Category.ESCALAMIENTO_GH: "Contactos de Gestión Humana",
    Category.FUERA_DE_ALCANCE: "Fuera de alcance",
}

# Nombre legible de cada documento para el panel "Fuente oficial".
DOCUMENT_TITLES = {
    "Auxilios_y_beneficios_Prebel_20260310.md": "Auxilios y beneficios (10/03/2026)",
    "Creditos_Prebel_20260310.md": "Créditos (10/03/2026)",
    "Vinculación_y_nomina_20260310.md": "Vinculación y nómina (10/03/2026)",
    "Glosario_Business_Partner_20260922.md": "Glosario Business Partner (22/09/2026)",
}
assert set(DOCUMENT_TITLES) == set(KNOWLEDGE_FILES)


def readable_sources(fuente: str) -> list[str]:
    """ "Creditos_Prebel_20260310.md → Vivienda; ..." → ["Créditos (10/03/2026) → Vivienda", ...]"""
    sources = []
    for part in re.split(r"\s*;\s*|\n+", fuente or ""):
        part = part.strip()
        if not part:
            continue
        for file_name, title in DOCUMENT_TITLES.items():
            part = part.replace(file_name, title)
        sources.append(part)
    return sources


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


# Límite de mensajes del chat (contra abusos, sobre todo sin código de acceso):
# WEB_MAX_MESSAGES_PER_HOUR por sesión y el cuádruple por dirección IP (así
# abrir sesiones nuevas no sirve para saltárselo).
MESSAGE_WINDOW_SECONDS = 60 * 60
IP_MULTIPLIER = 4


class _MessageCounter:
    """Cuenta mensajes por clave (sesión o IP) en la última hora."""

    def __init__(self) -> None:
        self._sent: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int) -> bool:
        """Anota un mensaje y dice si está dentro del límite."""
        with self._lock:
            now = time.monotonic()
            recent = [t for t in self._sent.get(key, []) if now - t < MESSAGE_WINDOW_SECONDS]
            if len(recent) >= limit:
                self._sent[key] = recent
                return False
            recent.append(now)
            self._sent[key] = recent
            return True

    def reset(self) -> None:
        with self._lock:
            self._sent.clear()


message_counter = _MessageCounter()


NO_ACCESS_CODE_WARNING = "Chat web SIN código de acceso: úsalo solo para demostraciones."


def warn_if_no_access_code(settings: Settings) -> bool:
    """Al arrancar: avisa en el log si el chat web quedó abierto sin código."""
    if settings.web_access_code.get_secret_value():
        return False
    logging.getLogger("app").warning(NO_ACCESS_CODE_WARNING)
    return True


def client_ip(request: Request) -> str:
    """Detrás de ngrok todas las visitas llegan desde 127.0.0.1; la IP real
    viene en X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "desconocido")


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
    welcome: str = Field(description="Mensaje de bienvenida del chat (menú web aprobado).")
    quick_actions: list[str] = Field(description="Botones de acceso rápido.")
    staff_types: list[Option]
    sites: list[Option]


@router.get("/config", response_model=WebConfig)
def web_config(settings: Settings = Depends(get_settings)) -> WebConfig:
    digits = re.sub(r"\D", "", settings.whatsapp_public_number)
    return WebConfig(
        whatsapp_url=f"https://wa.me/{digits}?text=Hola" if digits else None,
        access_code_required=bool(settings.web_access_code.get_secret_value()),
        welcome=msg.WEB_MENU,
        quick_actions=msg.QUICK_ACTIONS,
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

    client = client_ip(request)
    if limiter.blocked(client):
        raise HTTPException(429, "Demasiados intentos. Espera unos minutos e inténtalo de nuevo.")

    # compare_digest compara sin revelar, por el tiempo de respuesta, cuántas letras acertó.
    if not hmac.compare_digest(body.access_code.strip().encode(), expected.encode()):
        limiter.fail(client)
        raise HTTPException(401, "El código de acceso no es correcto.")

    limiter.reset(client)
    return SessionResponse(session_token=issue_session_token(salt))


# --- Chat (paso 9b) ---------------------------------------------------------------

def session_id_from_header(
    authorization: str = Header(default="", description="Bearer <session_token>"),
    settings: Settings = Depends(get_settings),
) -> str:
    token = authorization.removeprefix("Bearer ").strip()
    session_id = verify_session_token(token, settings.user_id_salt.get_secret_value())
    if session_id is None:
        raise HTTPException(401, "Tu sesión no es válida o expiró. Vuelve a entrar.")
    return session_id


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    staff_type: StaffType | None = None
    site: Site | None = None


class CategoryTag(BaseModel):
    value: str
    label: str


class ChatResponse(BaseModel):
    answer: str = Field(description="Respuesta en Markdown (la página la sanitiza antes de mostrarla).")
    notice: str | None = Field(description="Aviso de IA (solo en respuestas redactadas por el modelo).")
    category: CategoryTag | None = Field(description="Etiqueta de categoría; null en el menú.")
    sources: list[str] = Field(description="Panel 'Fuente oficial': documento → sección.")
    quick_actions: list[str]


@router.post("/chat", response_model=ChatResponse)
def chat(
    body: ChatRequest,
    request: Request,
    session_id: str = Depends(session_id_from_header),
    assistant: Assistant = Depends(get_assistant),
    settings: Settings = Depends(get_settings),
) -> ChatResponse:
    """Responde un mensaje del chat web. La función es normal (no async):
    FastAPI la ejecuta en otro hilo, así una consulta lenta no frena a las demás."""
    limit = settings.web_max_messages_per_hour
    if limit > 0 and not (
        message_counter.allow(f"sesion:{session_id}", limit)
        and message_counter.allow(f"ip:{client_ip(request)}", limit * IP_MULTIPLIER)
    ):
        raise HTTPException(429, msg.WEB_RATE_LIMITED)
    reply = assistant.answer(
        body.message, Channel.WEB, body.staff_type, body.site, user_id=f"web:{session_id}"
    )
    category = reply.classification.categoria_consulta
    return ChatResponse(
        answer=reply.text,
        notice=reply.notice,
        category=CategoryTag(value=category.value, label=CATEGORY_LABELS[category])
        if category in CATEGORY_LABELS else None,
        sources=readable_sources(reply.classification.fuente),
        quick_actions=reply.quick_actions,
    )


# --- Salir y borrar mis datos (paso 9c) -------------------------------------------

class ForgetResponse(BaseModel):
    deleted: bool = Field(description="True si había conversación guardada y se borró.")


@router.post("/forget", response_model=ForgetResponse)
def forget(
    session_id: str = Depends(session_id_from_header),
    settings: Settings = Depends(get_settings),
    history: HistoryBackend = Depends(get_history),
) -> ForgetResponse:
    """Borra la conversación y el perfil de esta sesión. Las métricas ya son
    anónimas (no guardan el ID de sesión, solo su huella) y se conservan."""
    user_key = hash_user_id(f"web:{session_id}", settings.user_id_salt.get_secret_value())
    try:
        return ForgetResponse(deleted=history.delete_user(user_key))
    except HistoryUnavailable:
        # Nunca se finge un borrado: la página muestra el error y no borra nada local.
        raise HTTPException(503, msg.DELETE_FAILED) from None
