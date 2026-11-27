"""Reenvía a SQL Server las métricas guardadas en el archivo de respaldo
(METRICS_FALLBACK_PATH) mientras SQL Server no estaba disponible.

Uso (con el entorno virtual activado):
    python -m scripts.resend_metrics

Las filas que no se puedan enviar se quedan en el archivo para el próximo intento.
"""

import sys

from app.config import get_settings
from app.storage.metrics import MetricsRecorder, resend_fallback


def main() -> int:
    settings = get_settings()
    recorder = MetricsRecorder.from_settings(settings)
    if recorder.connection_factory is None:
        print("METRICS_DB_SERVER está vacío en el .env: no hay a dónde reenviar.")
        return 1
    path = settings.metrics_fallback_file
    try:
        sent, pending = resend_fallback(path, recorder.connection_factory)
    except Exception as exc:  # noqa: BLE001
        print(f"No se pudo conectar a SQL Server: {exc}")
        print("Las métricas siguen guardadas en el archivo de respaldo.")
        return 1
    if sent == 0 and pending == 0:
        print(f"No hay métricas pendientes ({path}).")
    else:
        print(f"Enviadas: {sent}. Pendientes: {pending}.")
    return 0 if pending == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
