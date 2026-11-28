"""Canal WhatsApp por Twilio Sandbox (demo alternativa a Meta).

Mientras Meta bloquea la entrega (error 131031), Twilio permite hacer la demo
de WhatsApp con su número de pruebas ("Sandbox"). El canal de Meta
(whatsapp.py) no cambia: los dos pueden estar activos a la vez.

    POST /webhook/twilio → Twilio avisa que llegó un mensaje (formulario con
                           From, Body, MessageSid, NumMedia…). Se valida la
                           firma X-Twilio-Signature y se responde con TwiML,
                           el formato XML con el que Twilio sabe qué contestar.

Usa el mismo cerebro, formato de WhatsApp, historial, métricas (canal
"whatsapp_twilio"), enmascarado, "borrar mis datos" y descarte de duplicados
(por MessageSid) que el canal de Meta.

Twilio espera la respuesta en máximo 15 segundos: la respuesta se arma en la
misma petición (sin segundo plano), porque TwiML la devuelve directamente.
"""

import logging
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from twilio.request_validator import RequestValidator
from twilio.twiml.messaging_response import MessagingResponse

from app.brain.assistant import Assistant
from app.brain.formatter import split_for_whatsapp
from app.brain.messages import TECHNICAL_ERROR_MESSAGE, WHATSAPP_TEXT_ONLY
from app.brain.schemas import Channel
from app.channels.deps import get_assistant, get_history
from app.channels.whatsapp import mask_phone
from app.config import Settings, get_settings
from app.storage.history import HistoryBackend

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhook/twilio", tags=["WhatsApp (Twilio Sandbox)"])

# Twilio parte en varios mensajes los textos de más de 1600 caracteres; lo
# hacemos nosotros para cortar en párrafos y no a la mitad de una palabra.
TWILIO_MAX_CHARS = 1600


def phone_from_twilio(sender: str) -> str:
    """"whatsapp:+573001234567" → "573001234567" (igual que el wa_id de Meta,
    así la misma persona tiene la misma huella en los dos canales)."""
    return sender.removeprefix("whatsapp:").strip().lstrip("+")


def twiml(*messages: str) -> Response:
    """Respuesta TwiML: un <Message> por parte. Sin partes = no responder."""
    response = MessagingResponse()
    for text in messages:
        response.message(text)
    return Response(content=str(response), media_type="application/xml")


def check_enabled(settings: Settings = Depends(get_settings)) -> Settings:
    if not settings.twilio_enabled:
        raise HTTPException(404, "Not Found")  # Apagado: como si la ruta no existiera.
    if not settings.twilio_auth_token.get_secret_value() or not settings.twilio_webhook_url:
        raise HTTPException(503, "Twilio no está configurado (TWILIO_AUTH_TOKEN / TWILIO_WEBHOOK_URL).")
    return settings


@router.post("")
async def receive_twilio(
    request: Request,
    settings: Settings = Depends(check_enabled),
    assistant: Assistant = Depends(get_assistant),
    history: HistoryBackend = Depends(get_history),
) -> Response:
    # El formulario se lee a mano (form-urlencoded): así no hace falta otra librería.
    body = (await request.body()).decode("utf-8", errors="replace")
    params = dict(parse_qsl(body, keep_blank_values=True))

    # Twilio firma con la URL PÚBLICA (la de ngrok), no con la que ve el
    # servidor detrás del túnel: por eso se usa TWILIO_WEBHOOK_URL.
    validator = RequestValidator(settings.twilio_auth_token.get_secret_value())
    signature = request.headers.get("x-twilio-signature", "")
    if not validator.validate(settings.twilio_webhook_url, params, signature):
        logger.warning("Twilio: aviso con firma inválida, se rechaza (¿TWILIO_WEBHOOK_URL coincide con la del Sandbox?).")
        raise HTTPException(403, "Firma inválida.")

    message_sid = params.get("MessageSid", "")
    phone = phone_from_twilio(params.get("From", ""))
    if not message_sid or not phone:
        return twiml()
    who = mask_phone(phone)

    # Duplicados (mismo MessageSid): se responde una sola vez.
    if not history.claim_message(message_sid):
        logger.info("Twilio: mensaje duplicado de %s, se ignora.", who)
        return twiml()

    text = params.get("Body", "").strip()
    try:
        num_media = int(params.get("NumMedia", "0") or 0)
    except ValueError:
        num_media = 0
    if num_media > 0 or not text:
        return twiml(WHATSAPP_TEXT_ONLY)

    # El cerebro es síncrono (llama al modelo): se ejecuta en otro hilo para
    # no frenar las demás peticiones.
    try:
        reply = await run_in_threadpool(assistant.answer, text, Channel.WHATSAPP_TWILIO, user_id=phone)
    except Exception:  # noqa: BLE001 - el empleado siempre recibe una respuesta.
        logger.exception("Twilio: error atendiendo el mensaje de %s", who)
        return twiml(TECHNICAL_ERROR_MESSAGE)

    parts = split_for_whatsapp(reply.full_text, limit=TWILIO_MAX_CHARS)
    logger.info("Twilio: respondido a %s (%s, %s ms, %s mensaje(s)).", who, reply.handled_by, reply.total_ms, len(parts))
    return twiml(*parts)
