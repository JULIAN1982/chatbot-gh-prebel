"""Pruebas del script de suscripción (sin llamar a Meta)."""

from app.config import Settings
from scripts import whatsapp_subscribe as ws

WABA = "978582708266959"


def fake_settings(monkeypatch, token="token-secreto"):
    settings = Settings(_env_file=None, llm_base_url="x", llm_api_key="k", llm_model="m",
                        whatsapp_access_token=token, whatsapp_api_version="v23.0")
    monkeypatch.setattr(ws, "get_settings", lambda: settings)


def fake_meta(subscribed: list[str], post_ok=True):
    calls = []

    def call(method, path, token, version):
        calls.append((method, path))
        if path == "app":
            return {"id": "111", "name": "Preb-IA demo"}
        if method == "GET":
            return {"data": [{"whatsapp_business_api_data": {"id": i, "name": f"App {i}"}} for i in subscribed]}
        return {"success": post_ok}

    return call, calls


def test_subscribes_when_app_is_missing(monkeypatch, capsys):
    fake_settings(monkeypatch)
    call, calls = fake_meta([])
    assert ws.run(WABA, check_only=False, call=call) == 0
    assert ("POST", f"{WABA}/subscribed_apps") in calls
    out = capsys.readouterr().out
    assert "quedó suscrita" in out and "token-secreto" not in out


def test_does_nothing_when_already_subscribed(monkeypatch, capsys):
    fake_settings(monkeypatch)
    call, calls = fake_meta(["111"])
    assert ws.run(WABA, check_only=False, call=call) == 0
    assert not any(method == "POST" for method, _ in calls)
    assert "← tu app" in capsys.readouterr().out


def test_check_only_never_posts(monkeypatch):
    fake_settings(monkeypatch)
    call, calls = fake_meta(["999"])
    assert ws.run(WABA, check_only=True, call=call) == 1
    assert not any(method == "POST" for method, _ in calls)


def test_missing_token(monkeypatch, capsys):
    fake_settings(monkeypatch, token="")
    assert ws.run(WABA, check_only=False, call=lambda *a: {}) == 1
    assert "WHATSAPP_ACCESS_TOKEN" in capsys.readouterr().out


def test_meta_error_is_reported_without_token(monkeypatch, capsys):
    fake_settings(monkeypatch)

    def call(method, path, token, version):
        raise ws.GraphError("Meta respondió 401: Error validating access token (código 190, tipo OAuthException)")

    assert ws.run(WABA, check_only=False, call=call) == 1
    out = capsys.readouterr().out
    assert "190" in out and "token-secreto" not in out
