"""Diagnóstico de WhatsApp: ¿quién está bloqueado y por qué?

Consulta el campo health_status (estado de salud) del número de teléfono y de
la cuenta de WhatsApp Business (WABA), y lo explica en español. Sirve cuando
Meta acepta los mensajes pero luego fallan (por ejemplo, código 131031
"Business Account locked").

Uso (con el entorno virtual activado, desde la carpeta del proyecto):
    python -m scripts.whatsapp_health 978582708266959
    python -m scripts.whatsapp_health 978582708266959 --numero 1480367571818705

Usa WHATSAPP_ACCESS_TOKEN, WHATSAPP_API_VERSION y (si no pasas --numero)
WHATSAPP_PHONE_NUMBER_ID del .env. El token nunca se muestra.
"""

import argparse
import re
import sys
from typing import Any, Callable

from pydantic import ValidationError

from app.config import get_settings
from scripts.whatsapp_subscribe import GraphError, graph_call

ENTITY_NAMES = {
    "PHONE_NUMBER": "Número de teléfono",
    "WABA": "Cuenta de WhatsApp Business (WABA)",
    "BUSINESS": "Portafolio comercial (Meta Business)",
    "APP": "App de Meta",
    "MESSAGE_TEMPLATE": "Plantilla de mensaje",
}
CAN_SEND = {
    "AVAILABLE": "✅ DISPONIBLE: puede enviar mensajes",
    "LIMITED": "⚠️  LIMITADO: puede enviar, pero con restricciones",
    "BLOCKED": "❌ BLOQUEADO: no puede enviar mensajes",
}
REVIEW_STATUS = {"APPROVED": "aprobada", "PENDING": "en revisión", "REJECTED": "rechazada"}

# Campos extra que ayudan a entender el estado (si Meta no los da, se omiten).
PHONE_FIELDS = "health_status,display_phone_number,verified_name,status,quality_rating,name_status,code_verification_status"
WABA_FIELDS = "health_status,name,account_review_status,business_verification_status"


def describe_health(health: dict[str, Any]) -> list[str]:
    """Convierte health_status en líneas en español."""
    lines = [f"Estado general: {CAN_SEND.get(health.get('can_send_message', ''), health.get('can_send_message', '¿?'))}"]
    for entity in health.get("entities", []) or []:
        kind = entity.get("entity_type", "")
        name = ENTITY_NAMES.get(kind, kind or "Entidad")
        state = CAN_SEND.get(entity.get("can_send_message", ""), entity.get("can_send_message", "¿?"))
        lines.append(f"  • {name} (ID {entity.get('id', '¿?')}): {state}")
        for error in entity.get("errors", []) or []:
            lines.append(f"      Motivo (código {error.get('error_code', '¿?')}): {error.get('error_description', 'sin descripción')}")
            if error.get("possible_solution"):
                lines.append(f"      Solución que propone Meta: {error['possible_solution']}")
        for info in entity.get("additional_info", []) or []:
            lines.append(f"      Información adicional: {info}")
    return lines


def blocked_entities(*healths: dict[str, Any]) -> list[str]:
    names = []
    for health in healths:
        for entity in health.get("entities", []) or []:
            if entity.get("can_send_message") == "BLOCKED":
                label = f"{ENTITY_NAMES.get(entity.get('entity_type', ''), entity.get('entity_type'))} (ID {entity.get('id')})"
                if label not in names:
                    names.append(label)
    return names


def fetch(call: Callable, path: str, token: str, version: str) -> dict[str, Any] | None:
    try:
        return call("GET", path, token, version)
    except GraphError as exc:
        print(f"❌ No pude consultar {path.split('?')[0]}: {exc}")
        return None


def run(waba_id: str, phone_id: str, call: Callable = graph_call) -> int:
    settings = get_settings()
    token = settings.whatsapp_access_token.get_secret_value()
    version = settings.whatsapp_api_version
    if not token:
        print("❌ Falta WHATSAPP_ACCESS_TOKEN en el .env.")
        return 1

    phone = fetch(call, f"{phone_id}?fields={PHONE_FIELDS}", token, version)
    waba = fetch(call, f"{waba_id}?fields={WABA_FIELDS}", token, version)
    if phone is None and waba is None:
        print("   Revisa que el token no haya vencido (dura 24 horas) y que los IDs sean correctos.")
        return 1

    if phone is not None:
        print(f"\n=== Número de teléfono (Phone Number ID {phone_id}) ===")
        for key, label in (("display_phone_number", "Número"), ("verified_name", "Nombre visible"),
                           ("status", "Estado"), ("quality_rating", "Calidad"), ("name_status", "Estado del nombre")):
            if phone.get(key):
                print(f"{label}: {phone[key]}")
        for line in describe_health(phone.get("health_status", {})):
            print(line)

    if waba is not None:
        print(f"\n=== Cuenta de WhatsApp Business (WABA ID {waba_id}) ===")
        if waba.get("name"):
            print(f"Nombre: {waba['name']}")
        if waba.get("account_review_status"):
            status = waba["account_review_status"]
            print(f"Revisión de la cuenta: {REVIEW_STATUS.get(status, status)}")
        if waba.get("business_verification_status"):
            print(f"Verificación del negocio: {waba['business_verification_status']}")
        for line in describe_health(waba.get("health_status", {})):
            print(line)

    blocked = blocked_entities((phone or {}).get("health_status", {}), (waba or {}).get("health_status", {}))
    print("\n=== Resumen ===")
    if blocked:
        print("Está bloqueado: " + "; ".join(blocked) + ".")
        print("El motivo y la solución que propone Meta aparecen arriba, junto a cada entidad.")
        return 2
    print("Ninguna entidad aparece bloqueada en health_status.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Diagnóstico de bloqueo de WhatsApp (health_status).")
    parser.add_argument("waba_id", help="Identificador de la cuenta de WhatsApp Business (WABA ID).")
    parser.add_argument("--numero", default="", help="Phone Number ID (por defecto, WHATSAPP_PHONE_NUMBER_ID del .env).")
    args = parser.parse_args()
    try:
        settings = get_settings()
    except ValidationError:
        print("❌ Falta configurar el archivo .env.")
        return 1
    phone_id = args.numero or settings.whatsapp_phone_number_id
    for value, name in ((args.waba_id, "WABA ID"), (phone_id, "Phone Number ID")):
        if not re.fullmatch(r"\d{6,25}", value or ""):
            print(f"❌ El {name} debe tener solo números (revisa el argumento o el .env).")
            return 1
    return run(args.waba_id, phone_id)


if __name__ == "__main__":
    sys.exit(main())
