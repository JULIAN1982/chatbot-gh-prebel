"""Canal WhatsApp (WhatsApp Cloud API de Meta).

Un "webhook" es una dirección de nuestro servidor a la que Meta le avisa
cada vez que alguien escribe al número del bot:

    GET  /webhook/whatsapp → Meta comprueba que el webhook es nuestro
                             (WHATSAPP_VERIFY_TOKEN).
    POST /webhook/whatsapp → llega un mensaje. Se comprueba la firma
                             X-Hub-Signature-256 (WHATSAPP_APP_SECRET), se
                             responde 200 de inmediato y el mensaje se procesa
                             en segundo plano (Meta reintenta si tardamos).

Cada mensaje se atiende una sola vez (los duplicados se descartan por su ID),
pasa por el mismo cerebro que el chat web y la respuesta se parte en
mensajes de máximo 4096 caracteres.
"""

import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from app.brain.assistant import Assistant
from app.brain.formatter import split_for_whatsapp
from app.brain.messages import TECHNICAL_ERROR_MESSAGE, WHATSAPP_TEXT_ONLY
from app.brain.schemas import Channel
from app.channels.deps import get_assistant, get_history
from app.config import Settings, get_settings
from app.storage.history import HistoryBackend

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhook/whatsapp", tags=["WhatsApp"])

GRAPH_URL = "https://graph.facebook.com"
SEND_TIMEOUT_SECONDS = 15


def mask_phone(phone: str) -> str:
    """Para los logs: 573001234567 → 5730…4567 (nunca el número completo)."""
    return f"{phone[:4]}…{phone[-4:]}" if len(phone) > 8 else "…"


# --- Firma de Meta -------------------------------------------------------------------

def valid_signature(body: bytes, header: str, app_secret: str) -> bool:
    """Meta firma cada aviso con la clave secreta de la app. Si la firma no
    coincide, el aviso no viene de Meta y se rechaza."""
    if not header.startswith("sha256=") or not app_secret:
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header.removeprefix("sha256="), expected)


# --- Lectura del aviso -----------------------------------------------------------------

@dataclass
class IncomingMessage:
    message_id: str
    wa_id: str  # Número de quien escribe (formato internacional, sin "+")
    text: str | None  # None si no es texto (audio, imagen, sticker…)
    kind: str


def extract_messages(payload: dict) -> list[IncomingMessage]:
    """Saca los mensajes del aviso de Meta. Ignora los avisos de estado
    (enviado, entregado, leído), que no son mensajes de personas."""
    found = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            for message in value.get("messages", []) or []:
                kind = message.get("type", "")
                text = None
                if kind == "text":
                    text = (message.get("text") or {}).get("body")
                elif kind == "button":  # Respuesta a un botón de plantilla
                    text = (message.get("button") or {}).get("text")
                elif kind == "interactive":  # Respuesta a botones o listas
                    interactive = message.get("interactive") or {}
                    reply = interactive.get("button_reply") or interactive.get("list_reply") or {}
                    text = reply.get("title")
                if message.get("id") and message.get("from"):
                    found.append(IncomingMessage(message["id"], message["from"], text, kind))
    return found


# --- Avisos de estado (enviado, entregado, leído, fallido) ----------------------------

@dataclass
class StatusUpdate:
    message_id: str
    status: str  # sent | delivered | read | failed | ...
    recipient: str
    errors: list[dict]


def extract_statuses(payload: dict) -> list[StatusUpdate]:
    found = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            for status in value.get("statuses", []) or []:
                found.append(StatusUpdate(
                    message_id=str(status.get("id", "")),
                    status=str(status.get("status", "desconocido")),
                    recipient=str(status.get("recipient_id", "")),
                    errors=list(status.get("errors") or []),
                ))
    return found


def short_id(message_id: str) -> str:
    """Los IDs de Meta son largos (wamid.HBg…); para leerlos basta el final."""
    return f"…{message_id[-10:]}" if len(message_id) > 10 else message_id


def describe_error(error: dict) -> str:
    """Código, título, mensaje y detalle de un error de Meta, en una línea."""
    details = (error.get("error_data") or {}).get("details", "")
    parts = [f"código {error.get('code', '?')}", error.get("title", ""), error.get("message", ""), details]
    return " · ".join(str(p) for p in parts if p)


def log_status(update: StatusUpdate) -> None:
    who = mask_phone(update.recipient)
    if update.status == "failed":
        problems = "; ".join(describe_error(e) for e in update.errors) or "Meta no envió detalles"
        logger.warning("WhatsApp: el mensaje %s a %s FALLÓ: %s", short_id(update.message_id), who, problems)
        return
    logger.info("WhatsApp: mensaje %s a %s → %s", short_id(update.message_id), who, update.status)
    for error in update.errors:  # Algunos estados traen avisos aunque no hayan fallado.
        logger.warning("WhatsApp: aviso en %s: %s", short_id(update.message_id), describe_error(error))


# --- Envío de mensajes ---------------------------------------------------------------

class WhatsAppError(Exception):
    pass


class WhatsAppSender:
    """Envía mensajes por la API de WhatsApp (urllib, sin librerías extra)."""

    def __init__(self, access_token: str, phone_number_id: str, api_version: str) -> None:
        self._token = access_token
        self._url = f"{GRAPH_URL}/{api_version}/{phone_number_id}/messages"

    def _post(self, payload: dict) -> dict:
        request = urllib.request.Request(
            self._url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=SEND_TIMEOUT_SECONDS) as response:
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            raise WhatsAppError(f"Meta respondió {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise WhatsAppError(f"Sin conexión con Meta: {exc}") from exc

    def send_text(self, to: str, body: str) -> dict:
        response = self._post({
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": False, "body": body},
        })
        log_send_response(to, response)
        return response

    def mark_read_and_typing(self, message_id: str) -> None:
        """Marca el mensaje como leído y muestra "escribiendo…" en WhatsApp.
        Es un detalle de cortesía: si falla, no pasa nada."""
        try:
            self._post({
                "messaging_product": "whatsapp",
                "status": "read",
                "message_id": message_id,
                "typing_indicator": {"type": "text"},
            })
        except WhatsAppError as exc:
            logger.debug("No se pudo marcar como leído: %s", exc)


def log_send_response(to: str, response: dict) -> None:
    """Revisa lo que Meta contesta al enviar. "Aceptado" no significa
    "entregado": la entrega (o el fallo) llega después como aviso de estado."""
    message = (response.get("messages") or [{}])[0]
    contact = (response.get("contacts") or [{}])[0]
    logger.info(
        "WhatsApp: Meta aceptó el envío a %s (mensaje %s, estado %s).",
        mask_phone(to), short_id(str(message.get("id", "?"))), message.get("message_status", "sin estado"),
    )
    wa_id = str(contact.get("wa_id", ""))
    if wa_id and wa_id != to:
        logger.warning(
            "WhatsApp: Meta cambió el número de destino: enviamos a %s y Meta lo registró como %s.",
            mask_phone(to), mask_phone(wa_id),
        )
    for key in ("errors", "warnings"):
        for item in response.get(key) or []:
            logger.warning("WhatsApp: %s al enviar: %s", key, describe_error(item))


def get_sender(settings: Settings = Depends(get_settings)) -> WhatsAppSender:
    token = settings.whatsapp_access_token.get_secret_value()
    if not token or not settings.whatsapp_phone_number_id:
        raise HTTPException(503, "WhatsApp no está configurado (WHATSAPP_ACCESS_TOKEN / WHATSAPP_PHONE_NUMBER_ID).")
    return WhatsAppSender(token, settings.whatsapp_phone_number_id, settings.whatsapp_api_version)


# --- Atención de un mensaje (en segundo plano) ---------------------------------------

def handle_message(
    incoming: IncomingMessage, assistant: Assistant, history: HistoryBackend, sender: WhatsAppSender
) -> None:
    who = mask_phone(incoming.wa_id)
    if not history.claim_message(incoming.message_id):
        logger.info("Mensaje duplicado de %s, se ignora.", who)
        return
    sender.mark_read_and_typing(incoming.message_id)

    try:
        if not incoming.text or not incoming.text.strip():
            sender.send_text(incoming.wa_id, WHATSAPP_TEXT_ONLY)
            return
        reply = assistant.answer(incoming.text, Channel.WHATSAPP, user_id=incoming.wa_id)
        for part in split_for_whatsapp(reply.full_text):
            sender.send_text(incoming.wa_id, part)
        logger.info("Respondido a %s (%s, %s ms).", who, reply.handled_by, reply.total_ms)
    except WhatsAppError as exc:
        logger.error("No se pudo enviar la respuesta a %s: %s", who, exc)
    except Exception:  # noqa: BLE001 - un error no debe dejar a la persona sin respuesta.
        logger.exception("Error atendiendo el mensaje de %s", who)
        try:
            sender.send_text(incoming.wa_id, TECHNICAL_ERROR_MESSAGE)
        except WhatsAppError:
            pass


# --- Rutas -------------------------------------------------------------------------------

@router.get("", response_class=PlainTextResponse)
def verify_webhook(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
    settings: Settings = Depends(get_settings),
) -> str:
    """Meta llama aquí una vez, al configurar el webhook. Si la palabra
    secreta coincide, se le devuelve el número de desafío."""
    expected = settings.whatsapp_verify_token.get_secret_value()
    if mode == "subscribe" and expected and hmac.compare_digest(token, expected):
        logger.info("Webhook de WhatsApp verificado por Meta.")
        return challenge
    raise HTTPException(403, "Token de verificación incorrecto.")


@router.post("")
async def receive_webhook(
    request: Request,
    background: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    assistant: Assistant = Depends(get_assistant),
    history: HistoryBackend = Depends(get_history),
    sender: WhatsAppSender = Depends(get_sender),
) -> dict[str, str]:
    """Recibe los avisos de Meta. Responde 200 enseguida y atiende los
    mensajes después (BackgroundTasks), para que Meta no reintente."""
    body = await request.body()
    signature = request.headers.get("x-hub-signature-256", "")
    if not valid_signature(body, signature, settings.whatsapp_app_secret.get_secret_value()):
        logger.warning("Aviso de WhatsApp con firma inválida: se rechaza.")
        raise HTTPException(401, "Firma inválida.")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(400, "El aviso no es JSON válido.") from None

    for update in extract_statuses(payload):
        log_status(update)
    for incoming in extract_messages(payload):
        background.add_task(handle_message, incoming, assistant, history, sender)
    return {"status": "ok"}
