"""Revisión de la cuenta de prueba de Twilio (sin webhook).

Uso (con el entorno virtual activado, desde la carpeta del proyecto):
    python -m scripts.twilio_trial_check              # a) lista entrantes  b) envía la prueba
    python -m scripts.twilio_trial_check --solo-listar  # solo a)

a) Lista los últimos 5 mensajes que llegaron a TWILIO_SANDBOX_NUMBER: fecha,
   estado y los primeros 30 caracteres. Del remitente solo muestra los
   últimos 4 dígitos.
b) Envía "Prueba de Preb-IA" a TWILIO_TEST_TO y espera hasta 30 segundos el
   estado final (entregado, leído, fallido…) y el código de error si lo hay.

Usa TWILIO_ACCOUNT_SID y TWILIO_AUTH_TOKEN del .env sin mostrarlos.
"""

import argparse
import sys
import time
from typing import Any, Callable

from pydantic import ValidationError

from app.config import Settings, get_settings

TEST_BODY = "Prueba de Preb-IA"
FINAL_STATUSES = {"delivered", "read", "failed", "undelivered", "canceled"}
WAIT_SECONDS = 30

# Errores frecuentes de Twilio en WhatsApp, explicados en español.
KNOWN_ERRORS = {
    63015: "Ese número no está unido al Sandbox: envía de nuevo 'join …' desde el celular.",
    63016: "Fuera de la ventana de 24 horas: escríbele primero al Sandbox desde el celular y repite.",
    63007: "El número de origen no es un número de WhatsApp de esta cuenta: revisa TWILIO_SANDBOX_NUMBER.",
    21608: "Cuenta de prueba: solo puede enviar a números verificados en Twilio.",
    20003: "Autenticación fallida: revisa TWILIO_ACCOUNT_SID y TWILIO_AUTH_TOKEN.",
    20429: "Demasiadas solicitudes: espera unos segundos y repite.",
}


def mask(address: str | None) -> str:
    """whatsapp:+573001234567 → …4567 (solo los últimos 4 dígitos)."""
    digits = "".join(ch for ch in (address or "") if ch.isdigit())
    return f"…{digits[-4:]}" if len(digits) >= 4 else "…"


def preview(text: str | None, size: int = 30) -> str:
    text = " ".join((text or "").split())
    return text[:size] + ("…" if len(text) > size else "")


def explain(code: int | None) -> str:
    return KNOWN_ERRORS.get(code or 0, "")


def list_incoming(client: Any, sandbox: str, limit: int = 5) -> list[str]:
    """Últimos mensajes ENTRANTES al Sandbox, ya formateados para imprimir."""
    # Se piden más de 5 porque la lista también trae los enviados por el bot.
    messages = client.messages.list(to=sandbox, limit=limit * 4)
    incoming = [m for m in messages if str(getattr(m, "direction", "")).startswith("inbound")][:limit]
    lines = []
    for m in incoming:
        when = m.date_sent or m.date_created
        stamp = when.strftime("%Y-%m-%d %H:%M:%S") if when else "sin fecha"
        lines.append(f"  {stamp}  {m.status:<10}  de {mask(m.from_):<6}  \"{preview(m.body)}\"")
    return lines


def send_test(client: Any, sandbox: str, to: str, sleep: Callable[[float], None] = time.sleep) -> tuple[str, int | None, str]:
    """Envía la prueba y espera el estado final. Devuelve (estado, código, mensaje)."""
    message = client.messages.create(from_=sandbox, to=to, body=TEST_BODY)
    sid = message.sid
    status, code, error = message.status, message.error_code, message.error_message
    waited = 0.0
    while status not in FINAL_STATUSES and waited < WAIT_SECONDS:
        sleep(2)
        waited += 2
        current = client.messages(sid).fetch()
        status, code, error = current.status, current.error_code, current.error_message
    return status, code, error or ""


def run(settings: Settings, list_only: bool, client: Any = None, sleep: Callable[[float], None] = time.sleep) -> int:
    sid = settings.twilio_account_sid
    token = settings.twilio_auth_token.get_secret_value()
    sandbox = settings.twilio_sandbox_number
    missing = [name for name, value in (("TWILIO_ACCOUNT_SID", sid), ("TWILIO_AUTH_TOKEN", token),
                                        ("TWILIO_SANDBOX_NUMBER", sandbox)) if not value]
    if not list_only and not settings.twilio_test_to:
        missing.append("TWILIO_TEST_TO")
    if missing:
        print(f"❌ Faltan en el .env: {', '.join(missing)}")
        return 1
    if not sandbox.startswith("whatsapp:"):
        print("❌ TWILIO_SANDBOX_NUMBER debe empezar con 'whatsapp:' (ej. whatsapp:+17372508034).")
        return 1

    if client is None:
        from twilio.rest import Client

        client = Client(sid, token)

    from twilio.base.exceptions import TwilioRestException

    print(f"\n=== a) Últimos 5 mensajes entrantes a {sandbox} ===")
    try:
        lines = list_incoming(client, sandbox)
    except TwilioRestException as exc:
        print(f"❌ No pude listar los mensajes: código {exc.code} · {exc.msg}")
        hint = explain(exc.code)
        if hint:
            print(f"   {hint}")
        return 1
    print("\n".join(lines) if lines else "  (no hay mensajes entrantes todavía: escríbele al Sandbox desde tu celular)")

    if list_only:
        return 0

    print(f"\n=== b) Envío de prueba a {mask(settings.twilio_test_to)} ===")
    try:
        status, code, error = send_test(client, sandbox, settings.twilio_test_to, sleep=sleep)
    except TwilioRestException as exc:
        print(f"❌ Twilio rechazó el envío: código {exc.code} · {exc.msg}")
        hint = explain(exc.code)
        if hint:
            print(f"   {hint}")
        return 1

    print(f"Estado final: {status}")
    if code:
        print(f"Código de error: {code} · {error}")
        hint = explain(code)
        if hint:
            print(f"   {hint}")
        return 1
    if status in {"delivered", "read"}:
        print("✅ El mensaje llegó a tu WhatsApp.")
        return 0
    print("⚠️  Twilio no confirmó la entrega todavía. Revisa tu celular y vuelve a ejecutar --solo-listar.")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Revisión de la cuenta de prueba de Twilio (sin webhook).")
    parser.add_argument("--solo-listar", action="store_true", help="Solo lista los entrantes; no envía nada.")
    args = parser.parse_args()
    try:
        settings = get_settings()
    except ValidationError:
        print("❌ Falta configurar el archivo .env.")
        return 1
    return run(settings, args.solo_listar)


if __name__ == "__main__":
    sys.exit(main())
