"""Pruebas de las métricas. No se conectan a SQL Server: usan una conexión
falsa que guarda las filas en memoria o que falla a propósito.
"""

import json

from app.brain.assistant import Assistant
from app.brain.llm_client import LLMError
from app.brain.schemas import Channel, StaffType
from app.storage import metrics as metrics_module
from app.storage.history import HistoryStore
from app.storage.metrics import (
    COLUMNS,
    MetricRow,
    MetricsRecorder,
    build_connection_string,
    resend_fallback,
)
from tests.test_brain import FakeLLM, block

SALT = "sal-de-prueba"
REQUIRED_BY_HR = [
    "timestamp", "telefono_id", "es_recurrente", "categoria_consulta", "tema_especifico",
    "ruta_tomada", "requirio_escalamiento", "motivo_o_brecha",
]


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def executemany(self, sql, rows):
        if self.conn.fail:
            raise RuntimeError("SQL Server caído")
        self.conn.sql = sql
        self.conn.rows.extend(rows)


class FakeConnection:
    def __init__(self, fail=False):
        self.fail = fail
        self.rows = []
        self.sql = ""
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        pass

    def close(self):
        self.closed = True


def make(tmp_path, connection=None, reply="Respuesta.\n" + block(), **kwargs):
    connect = (lambda: connection) if connection else None
    recorder = MetricsRecorder(tmp_path / "metrics.jsonl", connect)
    assistant = Assistant(
        llm=FakeLLM(reply, **kwargs),
        history=HistoryStore(tmp_path / "h.db"),
        user_id_salt=SALT,
        metrics=recorder,
    )
    return assistant, recorder


def fallback_rows(tmp_path):
    path = tmp_path / "metrics.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- Campos ----------------------------------------------------------------------

def test_row_has_all_fields_required_by_hr():
    assert COLUMNS[: len(REQUIRED_BY_HR)] == REQUIRED_BY_HR
    for extra in ("canal", "tipo_personal", "sede", "pregunta_enmascarada", "tiempo_respuesta_ms", "modelo", "error"):
        assert extra in COLUMNS


def test_sql_columns_match_table_script():
    from pathlib import Path

    script = (Path(__file__).parent.parent / "scripts" / "create_metrics_table.sql").read_text(encoding="utf-8")
    for column in COLUMNS:
        assert column in script, column


# --- Registro --------------------------------------------------------------------

def test_model_answer_goes_to_sql_server_with_anonymous_id(tmp_path):
    conn = FakeConnection()
    assistant, _ = make(tmp_path, conn)
    reply = assistant.answer("Mi cédula es 1036123456, ¿cesantías?", Channel.WEB, StaffType.OPERATIVO, user_id="573001234567")
    assert reply.metrics_destination == "sql_server"
    values = dict(zip(COLUMNS, conn.rows[0]))
    assert values["telefono_id"] == reply.user_key and "573001234567" not in str(values)
    assert values["pregunta_enmascarada"] == "Mi cédula es [cédula oculta], ¿cesantías?"
    assert values["categoria_consulta"] == "vinculacion_y_nomina"
    assert values["ruta_tomada"] == "autoservicio_kb"
    assert values["tipo_personal"] == "operativo"
    assert values["atendido_por"] == "model"
    assert values["es_recurrente"] is False
    assert values["error"] is None
    assert values["timestamp"].tzinfo is None  # SQL Server DATETIME2 sin zona.
    assert conn.closed


def test_menu_is_recorded(tmp_path):
    conn = FakeConnection()
    assistant, _ = make(tmp_path, conn)
    assistant.answer("hola", Channel.WEB, user_id="s1")
    values = dict(zip(COLUMNS, conn.rows[0]))
    assert values["categoria_consulta"] == "menu_saludo" and values["ruta_tomada"] == "menu"
    assert values["atendido_por"] == "router"


def test_model_failure_is_recorded_with_error(tmp_path):
    conn = FakeConnection()
    assistant, _ = make(tmp_path, conn, error=LLMError("sin conexión"))
    assistant.answer("¿Cesantías?", Channel.WEB, user_id="s1")
    values = dict(zip(COLUMNS, conn.rows[0]))
    assert values["ruta_tomada"] == "no_disponible"
    assert values["motivo_o_brecha"] == "fallo del modelo"
    assert values["error"] == "sin conexión"


def test_sql_failure_goes_to_fallback_file_and_bot_keeps_answering(tmp_path):
    assistant, _ = make(tmp_path, FakeConnection(fail=True))
    reply = assistant.answer("¿Cesantías?", Channel.WEB, user_id="s1")
    assert reply.text == "Respuesta."
    assert reply.metrics_destination == "archivo"
    assert fallback_rows(tmp_path)[0]["categoria_consulta"] == "vinculacion_y_nomina"


def test_after_a_failure_sql_is_not_retried_for_a_while(tmp_path):
    calls = []

    def connect():
        calls.append(1)
        raise RuntimeError("no responde")

    recorder = MetricsRecorder(tmp_path / "metrics.jsonl", connect)
    row = sample_row()
    assert recorder.record(row) == "archivo"
    assert recorder.record(row) == "archivo"
    assert len(calls) == 1  # El segundo no esperó el tiempo de conexión.


def test_without_server_everything_goes_to_file(tmp_path):
    recorder = MetricsRecorder(tmp_path / "metrics.jsonl")
    assert recorder.record(sample_row()) == "archivo"


# --- Reenvío -----------------------------------------------------------------------

def sample_row(**overrides) -> MetricRow:
    from app.storage.history import now_colombia

    data = dict(
        timestamp=now_colombia(), telefono_id="a" * 64, es_recurrente=False,
        categoria_consulta="glosario_bp", tema_especifico="licencia", ruta_tomada="autoservicio_kb",
        requirio_escalamiento=False, motivo_o_brecha="", canal="whatsapp", tipo_personal=None,
        sede=None, pregunta_enmascarada="¿Licencia?", tiempo_respuesta_ms=1200, modelo="m",
        error=None, atendido_por="model", tokens_entrada=100, tokens_salida=50, tokens_cache=90,
        costo_usd=0.001,
    )
    data.update(overrides)
    return MetricRow(**data)


def test_resend_moves_fallback_rows_to_sql(tmp_path):
    recorder = MetricsRecorder(tmp_path / "metrics.jsonl")
    recorder.record(sample_row(tema_especifico="uno"))
    recorder.record(sample_row(tema_especifico="dos"))
    conn = FakeConnection()
    assert resend_fallback(tmp_path / "metrics.jsonl", lambda: conn) == (2, 0)
    assert [dict(zip(COLUMNS, r))["tema_especifico"] for r in conn.rows] == ["uno", "dos"]
    assert not (tmp_path / "metrics.jsonl").exists()


def test_resend_keeps_rows_that_fail(tmp_path):
    recorder = MetricsRecorder(tmp_path / "metrics.jsonl")
    recorder.record(sample_row())
    assert resend_fallback(tmp_path / "metrics.jsonl", lambda: FakeConnection(fail=True)) == (0, 1)
    assert len(fallback_rows(tmp_path)) == 1


def test_resend_with_nothing_pending(tmp_path):
    assert resend_fallback(tmp_path / "metrics.jsonl", lambda: FakeConnection()) == (0, 0)


def test_json_round_trip():
    row = sample_row()
    assert MetricRow.from_json(row.to_json()) == row


# --- Conexión ----------------------------------------------------------------------

def test_connection_string_windows_auth_and_sql_user():
    windows = build_connection_string("localhost", "ChatbotGH", "ODBC Driver 17 for SQL Server")
    assert "Trusted_Connection=yes" in windows and "UID" not in windows
    assert "DRIVER={ODBC Driver 17 for SQL Server}" in windows
    sql_user = build_connection_string("host.docker.internal", "ChatbotGH", "ODBC Driver 18 for SQL Server", "app", "cl;ave")
    assert "UID=app" in sql_user and "PWD={cl;ave}" in sql_user and "Trusted_Connection" not in sql_user


def test_insert_sql_brackets_timestamp_column():
    assert "[timestamp]" in metrics_module._INSERT_SQL
