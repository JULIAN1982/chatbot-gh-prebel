"""Pruebas del diagnóstico health_status (sin llamar a Meta)."""

from app.config import Settings
from scripts import whatsapp_health as wh
from scripts.whatsapp_subscribe import GraphError

WABA, PHONE_ID = "978582708266959", "1480367571818705"

BLOCKED_HEALTH = {
    "can_send_message": "BLOCKED",
    "entities": [
        {"entity_type": "PHONE_NUMBER", "id": PHONE_ID, "can_send_message": "AVAILABLE"},
        {"entity_type": "WABA", "id": WABA, "can_send_message": "BLOCKED",
         "errors": [{"error_code": 141010, "error_description": "The WhatsApp Business Account has been disabled.",
                     "possible_solution": "Request a review in Business Support Home."}]},
        {"entity_type": "BUSINESS", "id": "555", "can_send_message": "AVAILABLE"},
        {"entity_type": "APP", "id": "777", "can_send_message": "AVAILABLE"},
    ],
}


def use_settings(monkeypatch, token="token-secreto"):
    settings = Settings(_env_file=None, llm_base_url="x", llm_api_key="k", llm_model="m",
                        whatsapp_access_token=token)
    monkeypatch.setattr(wh, "get_settings", lambda: settings)


def fake_meta(health):
    def call(method, path, token, version):
        assert method == "GET"
        if path.startswith(PHONE_ID):
            return {"id": PHONE_ID, "display_phone_number": "+1 555 000 0000", "status": "CONNECTED",
                    "health_status": health}
        return {"id": WABA, "name": "Prueba", "account_review_status": "APPROVED", "health_status": health}
    return call


def test_explains_which_entity_is_blocked_and_why(monkeypatch, capsys):
    use_settings(monkeypatch)
    assert wh.run(WABA, PHONE_ID, call=fake_meta(BLOCKED_HEALTH)) == 2
    out = capsys.readouterr().out
    assert "Cuenta de WhatsApp Business (WABA) (ID 978582708266959): ❌ BLOQUEADO" in out
    assert "código 141010" in out and "disabled" in out
    assert "Solución que propone Meta" in out
    assert "Está bloqueado: Cuenta de WhatsApp Business (WABA) (ID 978582708266959)." in out
    assert "Revisión de la cuenta: aprobada" in out
    assert "token-secreto" not in out


def test_all_available(monkeypatch, capsys):
    use_settings(monkeypatch)
    health = {"can_send_message": "AVAILABLE",
              "entities": [{"entity_type": "WABA", "id": WABA, "can_send_message": "AVAILABLE"}]}
    assert wh.run(WABA, PHONE_ID, call=fake_meta(health)) == 0
    assert "Ninguna entidad aparece bloqueada" in capsys.readouterr().out


def test_meta_errors_are_reported(monkeypatch, capsys):
    use_settings(monkeypatch)

    def call(*args):
        raise GraphError("Meta respondió 401: Error validating access token (código 190, tipo OAuthException)")

    assert wh.run(WABA, PHONE_ID, call=call) == 1
    out = capsys.readouterr().out
    assert "código 190" in out and "vencido" in out and "token-secreto" not in out


def test_missing_token(monkeypatch, capsys):
    use_settings(monkeypatch, token="")
    assert wh.run(WABA, PHONE_ID, call=fake_meta({})) == 1
    assert "WHATSAPP_ACCESS_TOKEN" in capsys.readouterr().out
