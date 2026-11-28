"""El historial se comporta igual en SQLite y en SQL Server.

Las pruebas de SQL Server solo corren si las activas (usan tu SQL Server real,
en la base temporal tempdb y un esquema de pruebas que se crea y se borra solo):

    $env:PREBIA_TEST_SQLSERVER = "1"; python -m pytest tests/test_history_backends.py; Remove-Item Env:PREBIA_TEST_SQLSERVER

Opcionales: PREBIA_TEST_SQL_SERVER (por defecto localhost) y
PREBIA_TEST_SQL_DRIVER (por defecto "ODBC Driver 17 for SQL Server").
"""

import os
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app.brain.schemas import Site, StaffType
from app.storage.history import COLOMBIA_TZ, HistoryStore, HistoryUnavailable
from app.storage.history_sqlserver import ResilientHistory, SqlServerHistoryStore
from app.storage.metrics import build_connection_string

SCRIPT = Path(__file__).parent.parent / "scripts" / "create_history_tables.sql"
TEST_SCHEMA = "historial_pruebas"
SQLSERVER_ENABLED = os.environ.get("PREBIA_TEST_SQLSERVER") == "1"


def sqlserver_connect():
    import pyodbc

    conn_str = build_connection_string(
        os.environ.get("PREBIA_TEST_SQL_SERVER", "localhost"), "tempdb",
        os.environ.get("PREBIA_TEST_SQL_DRIVER", "ODBC Driver 17 for SQL Server"),
    )
    return lambda: pyodbc.connect(conn_str, timeout=5)


def table_ddl(schema: str) -> str:
    """El bloque <tablas> del script real, en otro esquema."""
    text = SCRIPT.read_text(encoding="utf-8")
    after_marker = text.split("-- <tablas>", 1)[1]
    block = after_marker.split("\n", 1)[1].split("-- </tablas>", 1)[0]  # Sin el resto de la línea del marcador.
    return block.replace("historial.", f"{schema}.")


@pytest.fixture(scope="module")
def sqlserver_schema():
    if not SQLSERVER_ENABLED:
        pytest.skip("Pruebas de SQL Server desactivadas (PREBIA_TEST_SQLSERVER=1 para activarlas).")
    connect = sqlserver_connect()
    conn = connect()
    cur = conn.cursor()
    drop = (f"DROP TABLE IF EXISTS {TEST_SCHEMA}.mensajes; DROP TABLE IF EXISTS {TEST_SCHEMA}.usuarios; "
            f"DROP TABLE IF EXISTS {TEST_SCHEMA}.mensajes_procesados;")
    cur.execute(f"IF SCHEMA_ID(N'{TEST_SCHEMA}') IS NOT NULL BEGIN {drop} END")
    cur.execute(f"IF SCHEMA_ID(N'{TEST_SCHEMA}') IS NULL EXEC(N'CREATE SCHEMA {TEST_SCHEMA}')")
    cur.execute(table_ddl(TEST_SCHEMA))
    conn.commit()
    conn.close()
    yield connect
    conn = connect()
    conn.cursor().execute(f"{drop} DROP SCHEMA {TEST_SCHEMA};")
    conn.commit()
    conn.close()


@pytest.fixture(params=["sqlite", "sqlserver"])
def store(request, tmp_path):
    """Un historial vacío de cada tipo (retención de 30 días, 4 mensajes)."""
    if request.param == "sqlite":
        return HistoryStore(tmp_path / "h.db", max_messages=4, retention_days=30)
    connect = request.getfixturevalue("sqlserver_schema")
    conn = connect()
    conn.cursor().execute(f"DELETE FROM {TEST_SCHEMA}.usuarios; DELETE FROM {TEST_SCHEMA}.mensajes_procesados;")
    conn.commit()
    conn.close()
    return SqlServerHistoryStore(connect, max_messages=4, retention_days=30, schema=TEST_SCHEMA)


DAY1 = datetime(2026, 11, 27, 8, 0, tzinfo=COLOMBIA_TZ)


# --- Mismo comportamiento en los dos ------------------------------------------------------

def test_recurrence(store):
    assert store.register_visit("u1", when=DAY1).is_returning is False
    assert store.register_visit("u1", when=DAY1 + timedelta(hours=5)).is_returning is False
    assert store.register_visit("u1", when=DAY1 + timedelta(days=1)).is_returning is True


def test_profile_and_pending(store):
    store.register_visit("u1", when=DAY1)
    store.update_profile("u1", staff_type=StaffType.OPERATIVO)
    store.update_profile("u1", site=Site.RIONEGRO)
    store.set_pending("u1", "staff_type", "¿Cesantías?")
    store.mark_staff_type_asked("u1")
    profile = store.get_profile("u1")
    assert profile.staff_type == StaffType.OPERATIVO and profile.site == Site.RIONEGRO
    assert profile.pending_action == "staff_type" and profile.pending_text == "¿Cesantías?"
    assert profile.staff_type_asked is True
    store.set_pending("u1", None)
    assert store.get_profile("u1").pending_action is None


def test_keeps_only_last_messages_in_order(store):
    store.register_visit("u1", when=DAY1)
    for i in range(3):
        store.add_exchange("u1", f"pregunta {i} ñandú", f"respuesta {i}")
    contents = [m["content"] for m in store.recent_messages("u1")]
    assert contents == ["pregunta 1 ñandú", "respuesta 1", "pregunta 2 ñandú", "respuesta 2"]


def test_users_are_isolated_and_delete_works(store):
    store.register_visit("u1", when=DAY1)
    store.register_visit("u2", when=DAY1)
    store.add_exchange("u1", "p", "r")
    store.add_exchange("u2", "p2", "r2")
    assert store.delete_user("u1") is True
    assert store.get_profile("u1") is None and store.recent_messages("u1") == []
    assert store.delete_user("u1") is False
    assert store.recent_messages("u2")


def test_purge_after_30_days(store):
    store.register_visit("viejo", when=DAY1 - timedelta(days=40))
    store.add_exchange("viejo", "p", "r")
    store.register_visit("activo", when=DAY1 - timedelta(days=10))
    assert store.purge_inactive(now=DAY1) == 1
    assert store.get_profile("viejo") is None and store.recent_messages("viejo") == []
    assert store.get_profile("activo") is not None


def test_whatsapp_duplicates(store):
    assert store.claim_message("wamid.1") is True
    assert store.claim_message("wamid.1") is False
    assert store.claim_message("wamid.2") is True


# --- Si la base no responde ------------------------------------------------------------------

class BrokenStore:
    """Imita un SQL Server caído: todo lanza error."""

    available = True

    def __getattr__(self, name):
        def fail(*args, **kwargs):
            raise ConnectionError("SQL Server no responde")
        return fail


def test_without_database_the_bot_keeps_working_without_memory(caplog):
    history = ResilientHistory(BrokenStore())
    visit = history.register_visit("u1")
    assert visit.is_returning is None
    assert visit.profile.staff_type_asked is True  # No pregunta lo que no podría recordar.
    assert history.recent_messages("u1") == []
    history.add_exchange("u1", "p", "r")  # No falla.
    history.set_pending("u1", "staff_type")
    assert history.available is False
    assert "Historial no disponible" in caplog.text


def test_without_database_duplicates_are_caught_in_memory():
    history = ResilientHistory(BrokenStore())
    assert history.claim_message("wamid.9") is True
    assert history.claim_message("wamid.9") is False


def test_without_database_deleting_raises_instead_of_pretending():
    history = ResilientHistory(BrokenStore())
    with pytest.raises(HistoryUnavailable):
        history.delete_user("u1")


def test_resilient_wrapper_passes_through_when_database_works(tmp_path):
    history = ResilientHistory(HistoryStore(tmp_path / "h.db"))
    history.register_visit("u1")
    history.add_exchange("u1", "p", "r")
    assert history.recent_messages("u1") and history.available
    assert history.delete_user("u1") is True


# --- Script SQL y configuración ---------------------------------------------------------------

def test_sql_script_permissions():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON SCHEMA::historial TO chatbot_metricas" in text
    assert "DENY SELECT, INSERT, UPDATE, DELETE ON SCHEMA::historial TO lectura_indicadores" in text
    # lectura_indicadores solo ve vistas, nunca la tabla de métricas ni el historial.
    grants = re.findall(r"GRANT SELECT ON (\S+)\s+TO lectura_indicadores", text)
    assert grants and all(g.startswith("dbo.vw_") for g in grants)
    # Las métricas siguen solo con INSERT para la app.
    login = (SCRIPT.parent / "create_sql_login.sql").read_text(encoding="utf-8")
    assert "GRANT INSERT ON dbo.metricas_interacciones TO chatbot_metricas" in login


def test_sqlserver_backend_requires_a_server():
    from pydantic import ValidationError

    from app.config import Settings

    base = dict(_env_file=None, llm_base_url="x", llm_api_key="k", llm_model="m")
    with pytest.raises(ValidationError, match="METRICS_DB_SERVER"):
        Settings(**base, history_backend="sqlserver", metrics_db_server="")
    assert Settings(**base).history_backend == "sqlite"  # Por defecto, nada cambia.
    assert Settings(**base, history_backend="sqlserver", metrics_db_server="localhost").history_backend == "sqlserver"


def test_schema_name_is_validated():
    with pytest.raises(ValueError):
        SqlServerHistoryStore(lambda: None, schema="historial; DROP TABLE x")


# --- Copia de SQLite a SQL Server --------------------------------------------------------------

from scripts import migrate_history_to_sqlserver as mig  # noqa: E402


def sample_sqlite(tmp_path):
    source = HistoryStore(tmp_path / "origen.db", max_messages=6, retention_days=0)
    source.register_visit("a" * 64, when=DAY1)
    source.update_profile("a" * 64, staff_type=StaffType.ADMINISTRATIVO, site=Site.COMERCIAL)
    source.add_exchange("a" * 64, "¿Cesantías?", "Requisitos…")
    source.register_visit("b" * 64, when=DAY1 + timedelta(days=1))
    source.claim_message("wamid.origen")
    return tmp_path / "origen.db"


def test_read_sqlite_does_not_modify_the_file(tmp_path):
    path = sample_sqlite(tmp_path)
    before = path.read_bytes()
    users, messages, processed = mig.read_sqlite(path)
    assert len(users) == 2 and len(messages["a" * 64]) == 2 and len(processed) == 1
    assert path.read_bytes() == before


def test_migration_copies_once_and_dry_run_writes_nothing(tmp_path, sqlserver_schema):
    connect = sqlserver_schema
    conn = connect()
    conn.cursor().execute(f"DELETE FROM {TEST_SCHEMA}.usuarios; DELETE FROM {TEST_SCHEMA}.mensajes_procesados;")
    conn.commit()
    conn.close()
    path = sample_sqlite(tmp_path)

    dry = mig.migrate(path, connect, schema=TEST_SCHEMA, dry_run=True)
    assert (dry.users_copied, dry.messages_copied, dry.processed_copied) == (2, 2, 1)
    target = SqlServerHistoryStore(connect, max_messages=6, retention_days=0, schema=TEST_SCHEMA)
    assert target.get_profile("a" * 64) is None  # El ensayo no escribió nada.

    real = mig.migrate(path, connect, schema=TEST_SCHEMA)
    assert (real.users_copied, real.messages_copied) == (2, 2)
    profile = target.get_profile("a" * 64)
    assert profile.staff_type == StaffType.ADMINISTRATIVO and profile.site == Site.COMERCIAL
    assert [m["content"] for m in target.recent_messages("a" * 64)] == ["¿Cesantías?", "Requisitos…"]
    assert target.claim_message("wamid.origen") is False  # Los duplicados se siguen reconociendo.

    again = mig.migrate(path, connect, schema=TEST_SCHEMA)
    assert (again.users_copied, again.users_skipped, again.processed_skipped) == (0, 2, 1)
    assert len(target.recent_messages("a" * 64)) == 2  # Nada se duplicó.
