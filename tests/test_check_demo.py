"""Pruebas de la revisión antes de la demo (sin red, sin SQL Server)."""

from app.config import Settings
from scripts import check_demo as cd


def settings(**overrides) -> Settings:
    values = dict(llm_base_url="x", llm_api_key="clave-secreta", llm_model="anthropic/claude-haiku-5.5",
                  user_id_salt="sal-larga", intranet_url="https://prebelnet.ejemplo.com")
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_env_check_never_prints_secrets():
    results = cd.check_env(settings())
    text = " ".join(r.detail for r in results)
    assert "clave-secreta" not in text and "sal-larga" not in text
    assert any(r.name == "INTRANET_URL" and r.status == cd.WARN for r in results)


def test_env_check_reports_missing_values():
    results = cd.check_env(settings(user_id_salt=""))
    assert results[0].status == cd.FAIL and "USER_ID_SALT" in results[0].detail


def test_knowledge_check_finds_the_four_documents():
    (result,) = cd.check_knowledge()
    assert result.status == cd.OK and result.detail.startswith("4/4")


def test_app_check_fails_cleanly_when_nothing_is_running():
    (result,) = cd.check_app("http://127.0.0.1:9")
    assert result.status == cd.FAIL and "no responde" in result.detail


def test_whatsapp_not_configured_is_a_warning():
    (result,) = cd.check_whatsapp(settings())
    assert result.status == cd.WARN


def test_summary_exit_code(capsys):
    ok = lambda: [cd.Result(cd.OK, "A", "bien")]  # noqa: E731
    bad = lambda: [cd.Result(cd.FAIL, "B", "mal")]  # noqa: E731
    assert cd.run("x", False, settings=settings(), checks=[ok]) == 0
    assert cd.run("x", False, settings=settings(), checks=[ok, bad]) == 1
    assert "1 problema(s) por resolver" in capsys.readouterr().out
