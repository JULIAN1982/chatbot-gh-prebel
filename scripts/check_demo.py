"""Revisión rápida antes de la demo: ¿está todo listo?

Uso (con el entorno virtual activado, desde la carpeta del proyecto):
    python -m scripts.check_demo
    python -m scripts.check_demo --url https://TU-DOMINIO.ngrok-free.dev
    python -m scripts.check_demo --modelo      # además prueba el modelo (cuesta < $0,001)

Revisa: el .env, los documentos, la app encendida, SQL Server, métricas
pendientes, el token de WhatsApp y (opcional) el modelo. Nunca muestra claves.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

from pydantic import ValidationError

from app.config import Settings, get_settings

OK, WARN, FAIL = "✅", "⚠️ ", "❌"


@dataclass
class Result:
    status: str
    name: str
    detail: str


def check_env(settings: Settings) -> list[Result]:
    results = []
    required = {
        "LLM_API_KEY": settings.llm_api_key.get_secret_value(),
        "LLM_MODEL": settings.llm_model,
        "USER_ID_SALT": settings.user_id_salt.get_secret_value(),
    }
    missing = [name for name, value in required.items() if not value]
    results.append(Result(FAIL if missing else OK, ".env obligatorio",
                          f"faltan: {', '.join(missing)}" if missing else f"modelo {settings.llm_model}"))
    if "cambia-esto" in settings.user_id_salt.get_secret_value():
        results.append(Result(WARN, "USER_ID_SALT", "sigue con el valor de ejemplo de .env.example"))
    if not settings.intranet_url or "ejemplo" in settings.intranet_url:
        results.append(Result(WARN, "INTRANET_URL", "es un valor de ejemplo: en la demo, explícalo como marcador"))
    code = settings.web_access_code.get_secret_value()
    results.append(Result(OK, "Código de acceso web", "activo" if code else "desactivado (se entra sin código)"))
    return results


def check_knowledge() -> list[Result]:
    from app.brain.knowledge import KNOWLEDGE_FILES, build_system_prompt

    try:
        prompt = build_system_prompt()
    except OSError as exc:
        return [Result(FAIL, "Documentos e instrucciones", str(exc))]
    found = sum(f'<documento nombre="{name}">' in prompt for name in KNOWLEDGE_FILES)
    status = OK if found == len(KNOWLEDGE_FILES) else FAIL
    return [Result(status, "Documentos e instrucciones", f"{found}/{len(KNOWLEDGE_FILES)} documentos, {len(prompt):,} caracteres")]


def check_app(url: str) -> list[Result]:
    request = urllib.request.Request(f"{url.rstrip('/')}/health", headers={"ngrok-skip-browser-warning": "1"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            data = json.loads(response.read())
        return [Result(OK, f"App en {url}", f"responde (versión {data.get('version', '?')})")]
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return [Result(FAIL, f"App en {url}", f"no responde ({exc}). ¿Está corriendo uvicorn o Docker? ¿y ngrok?")]


def check_sql(settings: Settings) -> list[Result]:
    from app.storage.metrics import MetricsRecorder

    connect = MetricsRecorder.from_settings(settings).connection_factory
    if connect is None:
        return [Result(WARN, "SQL Server", "METRICS_DB_SERVER vacío: las métricas solo van al archivo de respaldo")]
    try:
        connection = connect()
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT COUNT(*) FROM dbo.metricas_interacciones")
            total = cursor.fetchone()[0]
        finally:
            connection.close()
        return [Result(OK, "SQL Server (métricas)", f"conectado a {settings.metrics_db_name}: {total} filas")]
    except Exception as exc:  # noqa: BLE001
        return [Result(FAIL, "SQL Server (métricas)", f"no conecta: {str(exc)[:160]}")]


def check_history(settings: Settings) -> list[Result]:
    if settings.history_backend == "sqlite":
        return [Result(OK, "Historial", f"SQLite ({settings.history_db_file.name})")]
    from app.storage.metrics import MetricsRecorder

    connect = MetricsRecorder.from_settings(settings).connection_factory
    try:
        connection = connect()
        try:
            cursor = connection.cursor()
            cursor.execute("SELECT COUNT(*) FROM historial.usuarios")
            total = cursor.fetchone()[0]
        finally:
            connection.close()
        return [Result(OK, "Historial", f"SQL Server, esquema historial: {total} persona(s) con memoria")]
    except Exception as exc:  # noqa: BLE001
        return [Result(FAIL, "Historial", f"SQL Server no responde o falta el esquema: {str(exc)[:140]} "
                                          "(¿ejecutaste scripts\\create_history_tables.sql?)")]


def check_fallback(settings: Settings) -> list[Result]:
    path = settings.metrics_fallback_file
    pending = 0
    if path.exists():
        pending = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    if pending:
        return [Result(WARN, "Métricas en respaldo", f"{pending} pendientes: python -m scripts.resend_metrics")]
    return [Result(OK, "Métricas en respaldo", "ninguna pendiente")]


def check_whatsapp(settings: Settings) -> list[Result]:
    from scripts.whatsapp_subscribe import GraphError, graph_call

    token = settings.whatsapp_access_token.get_secret_value()
    phone_id = settings.whatsapp_phone_number_id
    if not token or not phone_id:
        return [Result(WARN, "WhatsApp", "sin configurar (solo se mostrará el chat web)")]
    try:
        data = graph_call("GET", f"{phone_id}?fields=display_phone_number,health_status", token,
                          settings.whatsapp_api_version)
    except GraphError as exc:
        hint = " (¿venció el token de 24 horas?)" if "190" in str(exc) else ""
        return [Result(FAIL, "WhatsApp", f"{exc}{hint}")]
    can_send = (data.get("health_status") or {}).get("can_send_message", "desconocido")
    status = {"AVAILABLE": OK, "LIMITED": WARN}.get(can_send, FAIL)
    detail = f"token válido, número {data.get('display_phone_number', '?')}, puede enviar: {can_send}"
    if status == FAIL:
        detail += " → ver python -m scripts.whatsapp_health <WABA_ID>"
    return [Result(status, "WhatsApp", detail)]


def check_model(settings: Settings) -> list[Result]:
    from app.brain.llm_client import LLMClient, LLMError

    try:
        result = LLMClient(settings).chat([{"role": "user", "content": "Responde solo: OK"}])
        return [Result(OK, "Modelo", f"{result.model} respondió en {result.latency_ms} ms")]
    except LLMError as exc:
        return [Result(FAIL, "Modelo", str(exc))]


def run(url: str, with_model: bool, settings: Settings | None = None,
        checks: list[Callable[[], list[Result]]] | None = None) -> int:
    if settings is None:
        try:
            settings = get_settings()
        except ValidationError:
            print(f"{FAIL} Falta configurar el archivo .env (copia .env.example y complétalo).")
            return 1
    if checks is None:
        checks = [
            lambda: check_env(settings),
            check_knowledge,
            lambda: check_app(url),
            lambda: check_sql(settings),
            lambda: check_history(settings),
            lambda: check_fallback(settings),
            lambda: check_whatsapp(settings),
        ]
        if with_model:
            checks.append(lambda: check_model(settings))

    results = [r for check in checks for r in check()]
    width = max(len(r.name) for r in results)
    print("\n=== Revisión antes de la demo ===")
    for r in results:
        print(f"{r.status} {r.name:<{width}}  {r.detail}")
    failures = sum(r.status == FAIL for r in results)
    warnings = sum(r.status == WARN for r in results)
    print(f"\n{'Todo listo.' if not failures else f'{failures} problema(s) por resolver.'}"
          f"{f' {warnings} aviso(s).' if warnings else ''}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Revisión rápida antes de la demo.")
    parser.add_argument("--url", default="http://localhost:8000", help="Dirección de la app (local o ngrok).")
    parser.add_argument("--modelo", action="store_true", help="Probar también el modelo (gasta crédito mínimo).")
    args = parser.parse_args()
    return run(args.url, args.modelo)


if __name__ == "__main__":
    sys.exit(main())
