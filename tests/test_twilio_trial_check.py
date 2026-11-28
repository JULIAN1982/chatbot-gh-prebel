"""Pruebas de scripts/twilio_trial_check.py con una API de Twilio simulada."""

from datetime import datetime, timezone
from types import SimpleNamespace

from twilio.base.exceptions import TwilioRestException

from app.config import Settings
from scripts import twilio_trial_check as tc

SANDBOX = "whatsapp:+17372508034"
ME = "whatsapp:+573001234567"


def settings(**overrides) -> Settings:
    values = dict(llm_base_url="x", llm_api_key="k", llm_model="m", twilio_account_sid="AC-secreto",
                  twilio_auth_token="token-secreto", twilio_sandbox_number=SANDBOX, twilio_test_to=ME)
    values.update(overrides)
    return Settings(_env_file=None, **values)


def msg(body, direction="inbound", status="received", sender=ME):
    return SimpleNamespace(body=body, direction=direction, status=status, from_=sender,
                           date_sent=datetime(2026, 11, 28, 14, 5, tzinfo=timezone.utc), date_created=None)


class FakeClient:
    def __init__(self, listed=None, statuses=("queued", "sent", "delivered"), error=None, create_error=None):
        self.listed = listed or []
        self.statuses = list(statuses)
        self.error = error
        self.create_error = create_error
        self.sent = []
        self.messages = self  # client.messages.list / .create / client.messages(sid).fetch()

    def list(self, to, limit):
        assert to == SANDBOX
        return self.listed[:limit]

    def create(self, from_, to, body):
        if self.create_error:
            raise self.create_error
        self.sent.append((from_, to, body))
        return SimpleNamespace(sid="SM1", status=self.statuses.pop(0), error_code=None, error_message=None)

    def __call__(self, sid):
        return self

    def fetch(self):
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        failed = status in {"failed", "undelivered"}
        return SimpleNamespace(status=status, error_code=self.error if failed else None,
                               error_message="Mensaje de Twilio" if failed else None)


def test_lists_only_incoming_and_hides_sender(capsys):
    client = FakeClient(listed=[msg("Hola, ¿cómo retiro mis cesantías para vivienda?"),
                                msg("respuesta del bot", direction="outbound-api")])
    assert tc.run(settings(), list_only=True, client=client) == 0
    out = capsys.readouterr().out
    assert "de …4567" in out and "3001234567" not in out
    assert "\"Hola, ¿cómo retiro mis cesantí…\"" in out  # 30 caracteres y "…"
    assert "respuesta del bot" not in out
    assert "AC-secreto" not in out and "token-secreto" not in out


def test_sends_test_message_and_reports_delivered(capsys):
    client = FakeClient()
    assert tc.run(settings(), list_only=False, client=client, sleep=lambda s: None) == 0
    assert client.sent == [(SANDBOX, ME, "Prueba de Preb-IA")]
    out = capsys.readouterr().out
    assert "Estado final: delivered" in out and "3001234567" not in out


def test_failed_delivery_shows_error_code_and_hint(capsys):
    client = FakeClient(statuses=("queued", "failed"), error=63015)
    assert tc.run(settings(), list_only=False, client=client, sleep=lambda s: None) == 1
    out = capsys.readouterr().out
    assert "Estado final: failed" in out and "Código de error: 63015" in out and "join" in out


def test_rejected_send_is_explained(capsys):
    error = TwilioRestException(400, "https://api.twilio.com", msg="Unable to create record", code=21608)
    assert tc.run(settings(), list_only=False, client=FakeClient(create_error=error), sleep=lambda s: None) == 1
    out = capsys.readouterr().out
    assert "código 21608" in out and "verificados" in out


def test_missing_variables(capsys):
    assert tc.run(settings(twilio_test_to="", twilio_auth_token=""), list_only=False, client=FakeClient()) == 1
    out = capsys.readouterr().out
    assert "TWILIO_AUTH_TOKEN" in out and "TWILIO_TEST_TO" in out


def test_sandbox_number_needs_whatsapp_prefix(capsys):
    assert tc.run(settings(twilio_sandbox_number="+17372508034"), list_only=True, client=FakeClient()) == 1
    assert "whatsapp:" in capsys.readouterr().out


def test_mask():
    assert tc.mask(ME) == "…4567" and tc.mask(None) == "…"
