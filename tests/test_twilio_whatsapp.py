"""Pruebas del canal WhatsApp por Twilio Sandbox. No llaman a Twilio ni al
modelo real: la firma se calcula con la librería oficial de Twilio y el
modelo es el falso de test_brain.
"""

import json
import xml.etree.ElementTree as ET

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.brain import messages as msg
from app.brain.assistant import Assistant
from app.channels import twilio_whatsapp as tw
from app.channels.deps import get_assistant, get_history
from app.config import Settings, get_settings
from app.storage.history import HistoryStore
from app.storage.metrics import MetricsRecorder
from app.storage.user_id import hash_user_id
from tests.test_brain import FakeLLM, block

AUTH_TOKEN = "token-de-twilio-de-prueba"
URL = "https://demo.ngrok-free.dev/webhook/twilio"
FROM = "whatsapp:+573001234567"
SALT = "sal"


def make_settings(**overrides) -> Settings:
    values = dict(llm_base_url="http://modelo.test", llm_api_key="k", llm_model="m", user_id_salt=SALT,
                  twilio_enabled=True, twilio_auth_token=AUTH_TOKEN, twilio_webhook_url=URL)
    values.update(overrides)
    return Settings(_env_file=None, **values)


def form(body="¿Cómo retiro cesantías?", sid="SM0001", num_media="0", sender=FROM, **extra):
    data = {"From": sender, "To": "whatsapp:+14155238886", "Body": body, "MessageSid": sid,
            "NumMedia": num_media, "AccountSid": "AC123"}
    data.update(extra)
    return data


def sign(data: dict, url: str = URL, token: str = AUTH_TOKEN) -> str:
    return RequestValidator(token).compute_signature(url, data)


def messages_of(response) -> list[str]:
    """Textos de los <Message> del TwiML."""
    root = ET.fromstring(response.text)
    assert root.tag == "Response"
    return [m.text or "" for m in root.iter("Message")]


@pytest.fixture
def env(tmp_path):
    llm = FakeLLM("Requisitos: **carta firmada**.\n" + block())
    store = HistoryStore(tmp_path / "h.db")
    metrics = MetricsRecorder(tmp_path / "metricas.jsonl")  # Sin SQL Server: van al archivo.
    assistant = Assistant(llm=llm, history=store, user_id_salt=SALT, metrics=metrics)
    app = FastAPI()
    app.include_router(tw.router)
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_assistant] = lambda: assistant
    app.dependency_overrides[get_history] = lambda: store
    client = TestClient(app)

    def post(data, signature=None):
        return client.post("/webhook/twilio", data=data, headers={"X-Twilio-Signature": signature or sign(data)})

    class Env:
        pass

    e = Env()
    e.post, e.llm, e.store, e.app, e.client = post, llm, store, app, client
    e.metrics_file = tmp_path / "metricas.jsonl"
    return e


def metric_rows(env) -> list[dict]:
    return [json.loads(line) for line in env.metrics_file.read_text(encoding="utf-8").splitlines()]


# --- Encendido / apagado y firma -------------------------------------------------------------

def test_disabled_returns_404(env):
    env.app.dependency_overrides[get_settings] = lambda: make_settings(twilio_enabled=False)
    data = form()
    assert env.post(data).status_code == 404


def test_valid_signature_is_accepted(env):
    response = env.post(form())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/xml")


@pytest.mark.parametrize("bad", ["", "firma-inventada", "signed-with-wrong-url", "signed-with-wrong-token"])
def test_invalid_signature_returns_403_and_does_nothing(env, bad):
    data = form()
    signature = {"signed-with-wrong-url": sign(data, url="http://localhost:8000/webhook/twilio"),
                 "signed-with-wrong-token": sign(data, token="otro-token")}.get(bad, bad)
    response = env.client.post("/webhook/twilio", data=data, headers={"X-Twilio-Signature": signature})
    assert response.status_code == 403
    assert env.llm.last_messages == []  # No llegó al cerebro.


def test_tampered_body_is_rejected(env):
    data = form()
    signature = sign(data)
    data["Body"] = "otro texto"
    assert env.post(data, signature=signature).status_code == 403


# --- Mensajes ---------------------------------------------------------------------------------

def test_text_message_uses_the_same_brain_as_whatsapp(env):
    first = messages_of(env.post(form(sid="SM1")))
    assert msg.ASK_STAFF_TYPE in first[0]  # Primera vez: pregunta el tipo de personal.

    answer = messages_of(env.post(form(body="1", sid="SM2")))
    assert answer[0].startswith("Requisitos: *carta firmada*.")  # Formato WhatsApp (un asterisco).
    assert answer[0].endswith(msg.AI_NOTICE)
    user_message = env.llm.last_messages[-1]["content"]
    assert "canal: whatsapp\n" in user_message  # Al modelo se le dice WhatsApp.
    assert user_message.endswith("¿Cómo retiro cesantías?")  # Responde la pregunta original.

    rows = metric_rows(env)
    assert {r["canal"] for r in rows} == {"whatsapp_twilio"}
    key = hash_user_id("573001234567", SALT)
    assert {r["telefono_id"] for r in rows} == {key}  # Misma huella que en el canal de Meta.
    assert "573001234567" not in env.metrics_file.read_text(encoding="utf-8")


def test_cedula_is_masked(env):
    env.post(form(body="hola", sid="SM1"))
    env.post(form(body="3", sid="SM2"))
    env.post(form(body="Mi cédula es 1036123456, ¿certificado?", sid="SM3"))
    assert "1036123456" not in env.llm.last_messages[-1]["content"]
    assert metric_rows(env)[-1]["pregunta_enmascarada"] == "Mi cédula es [cédula oculta], ¿certificado?"


def test_image_message_gets_text_only_answer(env):
    response = env.post(form(body="", num_media="1", MediaUrl0="https://api.twilio.com/x.jpg",
                             MediaContentType0="image/jpeg"))
    assert messages_of(response) == [msg.WHATSAPP_TEXT_ONLY]
    assert env.llm.last_messages == []


def test_duplicate_message_is_answered_once(env):
    data = form(sid="SM-REPETIDO")
    assert messages_of(env.post(data))
    assert messages_of(env.post(data)) == []  # Mismo MessageSid: TwiML vacío.


def test_delete_my_data(env):
    env.post(form(body="hola", sid="SM1"))
    env.post(form(body="3", sid="SM2"))
    env.post(form(body="¿Cesantías?", sid="SM3"))
    key = hash_user_id("573001234567", SALT)
    assert env.store.recent_messages(key)

    assert messages_of(env.post(form(body="borrar mis datos", sid="SM4"))) == [msg.WHATSAPP_DELETE_CONFIRM]
    assert messages_of(env.post(form(body="SI", sid="SM5"))) == [msg.WHATSAPP_DELETE_DONE]
    assert env.store.get_profile(key) is None and env.store.recent_messages(key) == []


def test_long_answers_are_split_in_1600_char_messages(env):
    env.llm.reply = "\n\n".join(f"Párrafo {i}: " + "x" * 700 for i in range(6)) + "\n" + block()
    env.post(form(body="hola", sid="SM1"))
    env.post(form(body="2", sid="SM2"))
    parts = messages_of(env.post(form(body="¿Todo?", sid="SM3")))
    assert len(parts) >= 3 and all(len(p) <= 1600 for p in parts)
    assert parts[-1].endswith(msg.AI_NOTICE)


def test_brain_error_still_answers(env, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("falla inesperada")

    monkeypatch.setattr(Assistant, "answer", boom)
    assert messages_of(env.post(form())) == [msg.TECHNICAL_ERROR_MESSAGE]


def test_missing_configuration_returns_503(env):
    env.app.dependency_overrides[get_settings] = lambda: make_settings(twilio_webhook_url="")
    assert env.post(form()).status_code == 503


def test_phone_from_twilio():
    assert tw.phone_from_twilio("whatsapp:+573001234567") == "573001234567"
    assert tw.phone_from_twilio("whatsapp:573001234567") == "573001234567"


def test_env_example_has_twilio_variables_without_values():
    from pathlib import Path
    import re

    env_example = (Path(__file__).parent.parent / ".env.example").read_text(encoding="utf-8")
    for var in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WEBHOOK_URL"):
        assert re.search(rf"(?m)^{var}=$", env_example), var
    assert re.search(r"(?m)^TWILIO_ENABLED=false$", env_example)


def test_channel_and_sql_accept_twilio():
    from pathlib import Path

    from app.brain.schemas import Channel

    assert Channel.WHATSAPP_TWILIO.is_whatsapp and Channel.WHATSAPP.is_whatsapp and not Channel.WEB.is_whatsapp
    assert Channel.WHATSAPP_TWILIO.prompt_value == "whatsapp"
    sql = (Path(__file__).parent.parent / "scripts" / "create_metrics_table.sql").read_text(encoding="utf-8")
    assert "canal IN ('whatsapp', 'web', 'whatsapp_twilio')" in sql
    assert "DROP CONSTRAINT CK_metricas_canal" in sql  # Bases ya creadas se actualizan al reejecutar.
