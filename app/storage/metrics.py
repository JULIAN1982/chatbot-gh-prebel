"""Métricas: una fila por interacción, en SQL Server (tabla de
scripts/create_metrics_table.sql). Nunca se muestran al usuario.

Si SQL Server no responde, la fila se escribe en el archivo de respaldo
(METRICS_FALLBACK_PATH, una fila JSON por línea) y el bot sigue respondiendo.
`python -m scripts.resend_metrics` la reenvía después.

Para no hacer esperar a cada empleado cuando SQL Server está caído, después
de un fallo se deja de intentar durante RETRY_AFTER_SECONDS y las filas van
directo al archivo.
"""

import json
import logging
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Protocol

logger = logging.getLogger(__name__)

TABLE = "dbo.metricas_interacciones"
RETRY_AFTER_SECONDS = 60
CONNECT_TIMEOUT_SECONDS = 3


@dataclass
class MetricRow:
    # Campos obligatorios (definidos por Gestión Humana).
    timestamp: datetime
    telefono_id: str | None
    es_recurrente: bool | None
    categoria_consulta: str
    tema_especifico: str
    ruta_tomada: str
    requirio_escalamiento: bool
    motivo_o_brecha: str
    # Campos adicionales.
    canal: str
    tipo_personal: str | None
    sede: str | None
    pregunta_enmascarada: str
    tiempo_respuesta_ms: int | None
    modelo: str | None
    error: str | None
    atendido_por: str  # "router" (sin modelo) o "model"
    tokens_entrada: int | None
    tokens_salida: int | None
    tokens_cache: int | None
    costo_usd: float | None

    def to_json(self) -> str:
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        return json.dumps(data, ensure_ascii=False)

    @classmethod
    def from_json(cls, line: str) -> "MetricRow":
        data = json.loads(line)
        data["timestamp"] = datetime.fromisoformat(data["timestamp"])
        return cls(**data)


COLUMNS = list(MetricRow.__dataclass_fields__)
_INSERT_SQL = (
    f"INSERT INTO {TABLE} ({', '.join(f'[{c}]' for c in COLUMNS)}) "
    f"VALUES ({', '.join('?' for _ in COLUMNS)})"
)


class Connection(Protocol):
    def cursor(self) -> Any: ...
    def commit(self) -> None: ...
    def close(self) -> None: ...


def build_connection_string(server: str, database: str, driver: str, user: str = "", password: str = "") -> str:
    parts = [f"DRIVER={{{driver}}}", f"SERVER={server}", f"DATABASE={database}"]
    if user:
        parts += [f"UID={user}", f"PWD={{{password}}}"]
    else:
        parts.append("Trusted_Connection=yes")  # Autenticación de Windows.
    # Servidor local sin certificado firmado (el driver 18 cifra por defecto).
    parts.append("TrustServerCertificate=yes")
    return ";".join(parts) + ";"


def _row_values(row: MetricRow) -> list[Any]:
    values = []
    for column in COLUMNS:
        value = getattr(row, column)
        if isinstance(value, datetime):
            value = value.replace(tzinfo=None)  # Se guarda en hora de Colombia.
        values.append(value)
    return values


def insert_rows(connection: Connection, rows: list[MetricRow]) -> None:
    cursor = connection.cursor()
    cursor.executemany(_INSERT_SQL, [_row_values(r) for r in rows])
    connection.commit()


class MetricsRecorder:
    def __init__(
        self,
        fallback_path: str | Path,
        connect: Callable[[], Connection] | None = None,
    ) -> None:
        """connect: función que abre la conexión a SQL Server, o None para
        guardar solo en el archivo de respaldo."""
        self._fallback = Path(fallback_path)
        self._connect = connect
        self._paused_until = 0.0
        self._lock = threading.Lock()

    @classmethod
    def from_settings(cls, settings: Any) -> "MetricsRecorder":
        connect = None
        if settings.metrics_db_server:
            conn_str = build_connection_string(
                settings.metrics_db_server,
                settings.metrics_db_name,
                settings.metrics_db_driver,
                settings.metrics_db_user,
                settings.metrics_db_password.get_secret_value(),
            )

            def connect() -> Connection:
                import pyodbc  # Solo se importa si hay SQL Server configurado.

                return pyodbc.connect(conn_str, timeout=CONNECT_TIMEOUT_SECONDS)

        return cls(settings.metrics_fallback_file, connect)

    @property
    def connection_factory(self) -> Callable[[], Connection] | None:
        """Función que abre la conexión a SQL Server (None = solo archivo)."""
        return self._connect

    def record(self, row: MetricRow) -> str:
        """Guarda la fila. Devuelve "sql_server" o "archivo" (dónde quedó).
        Nunca lanza errores: las métricas no pueden tumbar el bot."""
        if self._connect is not None and time.monotonic() >= self._paused_until:
            try:
                connection = self._connect()
                try:
                    insert_rows(connection, [row])
                finally:
                    connection.close()
                return "sql_server"
            except Exception as exc:  # noqa: BLE001 - cualquier fallo va al respaldo.
                self._paused_until = time.monotonic() + RETRY_AFTER_SECONDS
                logger.warning("SQL Server no disponible; la métrica va al archivo de respaldo: %s", exc)
        try:
            self._append_fallback(row)
        except OSError as exc:
            logger.error("No se pudo guardar la métrica ni en el archivo de respaldo: %s", exc)
            return "perdida"
        return "archivo"

    def _append_fallback(self, row: MetricRow) -> None:
        with self._lock:
            self._fallback.parent.mkdir(parents=True, exist_ok=True)
            with self._fallback.open("a", encoding="utf-8") as f:
                f.write(row.to_json() + "\n")


def resend_fallback(fallback_path: str | Path, connect: Callable[[], Connection]) -> tuple[int, int]:
    """Reenvía a SQL Server las filas del archivo de respaldo.

    Devuelve (enviadas, pendientes). Las que fallan se quedan en el archivo.
    """
    path = Path(fallback_path)
    if not path.exists() and not path.with_suffix(path.suffix + ".enviando").exists():
        return 0, 0
    sending = path.with_suffix(path.suffix + ".enviando")
    if path.exists():
        # Se mueve el archivo para que el bot pueda seguir escribiendo uno nuevo.
        # Si quedó un ".enviando" de un intento anterior, se suma a ese.
        taken = path.with_suffix(path.suffix + ".tomado")
        path.replace(taken)
        with sending.open("a", encoding="utf-8") as f:
            f.write(taken.read_text(encoding="utf-8"))
        taken.unlink()
    lines = [line for line in sending.read_text(encoding="utf-8").splitlines() if line.strip()]

    sent, failed = 0, []
    connection = connect()
    try:
        for line in lines:
            try:
                insert_rows(connection, [MetricRow.from_json(line)])
                sent += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("No se pudo reenviar una fila: %s", exc)
                failed.append(line)
    finally:
        connection.close()

    if failed:
        with path.open("a", encoding="utf-8") as f:
            f.write("\n".join(failed) + "\n")
    sending.unlink()
    return sent, len(failed)
