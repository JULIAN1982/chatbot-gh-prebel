"""Suscribe la app de Meta a la cuenta de WhatsApp Business (WABA).

Si el webhook responde al botón "Probar" de Meta pero los mensajes reales del
celular no llegan, casi siempre es porque la cuenta de WhatsApp Business no
está suscrita a la app. Este script lo revisa y, si hace falta, lo arregla.

Uso (con el entorno virtual activado, desde la carpeta del proyecto):
    python -m scripts.whatsapp_subscribe 978582708266959            # revisa y suscribe si falta
    python -m scripts.whatsapp_subscribe 978582708266959 --solo-revisar

Usa WHATSAPP_ACCESS_TOKEN y WHATSAPP_API_VERSION del .env. El token nunca se
muestra: va en el encabezado Authorization, no en la dirección.
"""

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from typing import Any

from pydantic import ValidationError

from app.config import get_settings

GRAPH_URL = "https://graph.facebook.com"


class GraphError(Exception):
    pass


def graph_call(method: str, path: str, token: str, version: str) -> dict[str, Any]:
    """Llama a la API Graph de Meta y devuelve la respuesta en JSON."""
    request = urllib.request.Request(
        f"{GRAPH_URL}/{version}/{path}",
        headers={"Authorization": f"Bearer {token}"},
        method=method,
        data=b"" if method == "POST" else None,
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            error = json.loads(exc.read()).get("error", {})
            detail = f"{error.get('message', '')} (código {error.get('code')}, tipo {error.get('type')})"
        except (ValueError, AttributeError):
            detail = f"HTTP {exc.code}"
        raise GraphError(f"Meta respondió {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise GraphError(f"Sin conexión con Meta: {exc}") from exc


def subscribed_apps(data: dict[str, Any]) -> list[dict[str, str]]:
    """Lista de apps suscritas: [{"id": ..., "name": ...}, ...]."""
    apps = []
    for item in data.get("data", []) or []:
        info = item.get("whatsapp_business_api_data") or item
        apps.append({"id": str(info.get("id", "")), "name": info.get("name", "(sin nombre)")})
    return apps


def run(waba_id: str, check_only: bool, call=graph_call) -> int:
    settings = get_settings()
    token = settings.whatsapp_access_token.get_secret_value()
    version = settings.whatsapp_api_version
    if not token:
        print("❌ Falta WHATSAPP_ACCESS_TOKEN en el .env.")
        return 1

    # 1. ¿Qué app es la dueña del token?
    try:
        my_app = call("GET", "app", token, version)
        my_app_id = str(my_app.get("id", ""))
        print(f"Tu app (dueña del token): {my_app.get('name', '(sin nombre)')} · ID {my_app_id}")
    except GraphError as exc:
        my_app_id = ""
        print(f"⚠️  No pude identificar tu app con el token ({exc}). Sigo de todas formas.")

    # 2. Apps suscritas a la cuenta de WhatsApp Business.
    try:
        apps = subscribed_apps(call("GET", f"{waba_id}/subscribed_apps", token, version))
    except GraphError as exc:
        print(f"❌ No pude consultar la cuenta {waba_id}: {exc}")
        print("   Revisa que el WABA ID sea correcto y que el token no haya vencido (dura 24 horas).")
        return 1

    if apps:
        print(f"Apps suscritas a la cuenta {waba_id}:")
        for app in apps:
            mark = "  ← tu app" if my_app_id and app["id"] == my_app_id else ""
            print(f"  - {app['name']} · ID {app['id']}{mark}")
    else:
        print(f"La cuenta {waba_id} no tiene ninguna app suscrita.")

    already = any(app["id"] == my_app_id for app in apps) if my_app_id else bool(apps)
    if already:
        print("✅ Tu app ya está suscrita. No hay nada que cambiar.")
        return 0
    if check_only:
        print("ℹ️  Tu app NO está suscrita. Ejecuta el script sin --solo-revisar para suscribirla.")
        return 1

    # 3. Suscribir la app.
    try:
        result = call("POST", f"{waba_id}/subscribed_apps", token, version)
    except GraphError as exc:
        print(f"❌ No se pudo suscribir la app: {exc}")
        return 1
    if result.get("success"):
        print("✅ Listo: tu app quedó suscrita. Escribe de nuevo desde tu celular al número de prueba.")
        return 0
    print(f"⚠️  Meta respondió sin confirmar la suscripción: {result}")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Suscribe la app de Meta a la cuenta de WhatsApp Business.")
    parser.add_argument("waba_id", help="Identificador de la cuenta de WhatsApp Business (WABA ID).")
    parser.add_argument("--solo-revisar", action="store_true", help="Solo consulta; no suscribe.")
    args = parser.parse_args()
    if not re.fullmatch(r"\d{6,25}", args.waba_id):
        print("❌ El WABA ID debe tener solo números.")
        return 1
    try:
        get_settings()
    except ValidationError:
        print("❌ Falta configurar el archivo .env.")
        return 1
    return run(args.waba_id, args.solo_revisar)


if __name__ == "__main__":
    sys.exit(main())
