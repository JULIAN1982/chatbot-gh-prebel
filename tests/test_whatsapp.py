"""Pruebas del canal WhatsApp. No llaman a Meta ni al modelo real: usan un
enviador falso que guarda los mensajes y el modelo falso de test_brain.
"""

import hashlib
from pathlib import Path
import hmac
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.brain import messages as msg
from app.brain.assistant import Assistant
from app.channels import whatsapp
from app.channels.deps import get_assistant, get_history
from app.config import Settings, get_settings
from app.storage.history import HistoryStore
from tests.test_brain import FakeLLM, block

SECRET = "secreto-de-la-app"
PHONE = "573001234567"


def make_settings(**overrides) -> Settings:
    values = dict(
        llm_base_url="http://modelo.test", llm_api_key="k", llm_model="m", user_id_salt="sal",
        whatsapp_access_token="token-meta", whatsapp_phone_number_id="111", whatsapp_verify_token="palabra",
        whatsapp_app_secret=SECRET,
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


class FakeSender:
    def __init__(self, fail=False):
        self.sent: list[tuple[str, str]] = []
        self.read: list[str] = []
        self.fail = fail

    def send_text(self, to, body):
        if self.fail:
            raise whatsapp.WhatsAppError("Meta caído")
        self.sent.append((to, body))

    def mark_read_and_typing(self, message_id):
        self.read.append(message_id)


def text_payload(text="¿Cómo retiro cesantías?", message_id="wamid.1", sender=PHONE, kind="text"):
    message = {"from": sender, "id": message_id, "timestamp": "1764270000", "type": kind}
    if kind == "text":
        message["text"] = {"body": text}
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{
        "field": "messages", "value": {"messaging_product": "whatsapp", "messages": [message]}}]}]}


def sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


@pytest.fixture
def env(tmp_path):
    fake_llm = FakeLLM("Requisitos: *carta firmada*.\n" + block())
    store = HistoryStore(tmp_path / "h.db")
    assistant = Assistant(llm=fake_llm, history=store, user_id_salt="sal")
    sender = FakeSender()
    app = FastAPI()
    app.include_router(whatsapp.router)
    app.dependency_overrides[get_settings] = lambda: make_settings()
    app.dependency_overrides[get_assistant] = lambda: assistant
    app.dependency_overrides[get_history] = lambda: store
    app.dependency_overrides[whatsapp.get_sender] = lambda: sender
    client = TestClient(app)

    def post(payload, signature=None):
        body = json.dumps(payload).encode()
        return client.post("/webhook/whatsapp", content=body,
                           headers={"X-Hub-Signature-256": signature or sign(body), "Content-Type": "application/json"})

    class Env:
        pass

    e = Env()
    e.client, e.post, e.sender, e.llm, e.store, e.app = client, post, sender, fake_llm, store, app
    return e


# --- Verificación del webhook ---------------------------------------------------------

def test_meta_verification_with_right_token(env):
    r = env.client.get("/webhook/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "palabra", "hub.challenge": "12345"})
    assert r.status_code == 200 and r.text == "12345"


@pytest.mark.parametrize("params", [
    {"hub.mode": "subscribe", "hub.verify_token": "otra", "hub.challenge": "1"},
    {"hub.mode": "otro", "hub.verify_token": "palabra", "hub.challenge": "1"},
    {},
])
def test_meta_verification_rejects_wrong_token(env, params):
    assert env.client.get("/webhook/whatsapp", params=params).status_code == 403


# --- Firma ------------------------------------------------------------------------------

def test_invalid_signature_is_rejected_and_nothing_is_sent(env):
    r = env.post(text_payload(), signature=sign(b"otro cuerpo"))
    assert r.status_code == 401
    assert env.sender.sent == []


def test_missing_signature_is_rejected(env):
    body = json.dumps(text_payload()).encode()
    r = env.client.post("/webhook/whatsapp", content=body)
    assert r.status_code == 401


def test_valid_signature_function():
    assert whatsapp.valid_signature(b"hola", sign(b"hola"), SECRET)
    assert not whatsapp.valid_signature(b"hola", sign(b"hola"), "otra")
    assert not whatsapp.valid_signature(b"hola", "", SECRET)


# --- Atención de mensajes -----------------------------------------------------------------

def test_first_message_asks_staff_type_then_answers_the_question(env):
    assert env.post(text_payload()).json() == {"status": "ok"}
    to, body = env.sender.sent[0]
    assert to == PHONE and msg.ASK_STAFF_TYPE in body
    assert env.sender.read == ["wamid.1"]  # Marcado como leído con "escribiendo…".

    env.post(text_payload("1", message_id="wamid.2"))
    to, body = env.sender.sent[1]
    assert body.startswith("Requisitos: *carta firmada*.")
    assert body.endswith(msg.AI_NOTICE)  # Respuesta del modelo: lleva el aviso.
    assert "tipo_personal: operativo" in env.llm.last_messages[-1]["content"]


def test_duplicate_message_is_answered_only_once(env):
    env.post(text_payload())
    env.post(text_payload())  # Meta reenvía el mismo ID.
    assert len(env.sender.sent) == 1


def test_non_text_messages_get_a_polite_answer(env):
    env.post(text_payload(kind="audio"))
    assert env.sender.sent == [(PHONE, msg.WHATSAPP_TEXT_ONLY)]


def test_status_updates_are_ignored(env):
    payload = {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.9", "status": "delivered"}]}}]}]}
    assert env.post(payload).status_code == 200
    assert env.sender.sent == []


def test_router_answers_without_ai_notice_in_whatsapp_format(env):
    env.post(text_payload("hola", message_id="a"))        # Pregunta el tipo de personal
    env.post(text_payload("3", message_id="b"))           # Administrativo → menú
    env.post(text_payload("asesor", message_id="c"))
    menu, handoff = env.sender.sent[1][1], env.sender.sent[2][1]
    assert menu == msg.WHATSAPP_MENU
    assert "Shirley Silgado" in handoff and msg.AI_NOTICE not in handoff


def test_long_answers_are_split_in_whatsapp_sized_messages(env):
    long_text = "\n\n".join(f"Párrafo {i}: " + "x" * 1000 for i in range(8))
    env.llm.reply = long_text + "\n" + block()
    env.post(text_payload("hola", message_id="a"))
    env.post(text_payload("2", message_id="b"))  # Impulso → responde "hola" con el menú
    env.post(text_payload("¿Cuéntame todo?", message_id="c"))
    parts = [body for _, body in env.sender.sent[2:]]
    assert len(parts) >= 3 and all(len(p) <= 4096 for p in parts)
    assert parts[-1].endswith(msg.AI_NOTICE)


def test_send_failure_does_not_break_the_webhook(env):
    env.app.dependency_overrides[whatsapp.get_sender] = lambda: FakeSender(fail=True)
    assert env.post(text_payload()).status_code == 200


def test_whatsapp_not_configured_returns_503(env):
    env.app.dependency_overrides.pop(whatsapp.get_sender)
    env.app.dependency_overrides[get_settings] = lambda: make_settings(whatsapp_access_token="")
    assert env.post(text_payload()).status_code == 503


# --- Utilidades -----------------------------------------------------------------------------

def test_extract_interactive_replies():
    payload = text_payload(kind="interactive")
    payload["entry"][0]["changes"][0]["value"]["messages"][0]["interactive"] = {
        "type": "button_reply", "button_reply": {"id": "1", "title": "Nómina"}}
    (incoming,) = whatsapp.extract_messages(payload)
    assert incoming.text == "Nómina"


def test_phone_is_masked_in_logs():
    assert whatsapp.mask_phone(PHONE) == "5730…4567"


def test_claim_message(tmp_path):
    store = HistoryStore(tmp_path / "h.db")
    assert store.claim_message("wamid.x") is True
    assert store.claim_message("wamid.x") is False


# --- "borrar mis datos" ------------------------------------------------------------------

from app.brain.router import is_delete_command, parse_yes_no  # noqa: E402
from app.storage.user_id import hash_user_id  # noqa: E402


def start_conversation(env):
    env.post(text_payload("hola", message_id="h1"))
    env.post(text_payload("3", message_id="h2"))  # Administrativo → menú
    env.post(text_payload("¿Cesantías?", message_id="h3"))  # Llega al modelo y se guarda
    key = hash_user_id(PHONE, "sal")
    assert env.store.recent_messages(key)
    return key


@pytest.mark.parametrize("text", ["borrar mis datos", "Borrar mis datos.", "quiero eliminar mis datos", "BORRA MI CONVERSACIÓN"])
def test_delete_command_variants(text):
    assert is_delete_command(text)


@pytest.mark.parametrize("text", ["¿Cómo actualizo mis datos?", "borrar", "¿Se pueden borrar mis datos de la EPS?"])
def test_not_delete_commands(text):
    assert not is_delete_command(text)


def test_yes_no():
    assert parse_yes_no("Sí") is True and parse_yes_no("si, borrar") is True
    assert parse_yes_no("No") is False and parse_yes_no("cancelar") is False
    assert parse_yes_no("¿y las cesantías?") is None


def test_delete_asks_confirmation_and_deletes_on_yes(env):
    key = start_conversation(env)
    env.post(text_payload("borrar mis datos", message_id="d1"))
    assert env.sender.sent[-1][1] == msg.WHATSAPP_DELETE_CONFIRM
    assert env.store.get_profile(key) is not None  # Aún no se borra nada.

    env.post(text_payload("Sí", message_id="d2"))
    assert env.sender.sent[-1][1] == msg.WHATSAPP_DELETE_DONE
    assert env.store.get_profile(key) is None and env.store.recent_messages(key) == []

    # Al volver a escribir empieza de cero: pregunta otra vez el tipo de personal.
    env.post(text_payload("hola", message_id="d3"))
    assert msg.ASK_STAFF_TYPE in env.sender.sent[-1][1]


def test_delete_cancelled_on_no(env):
    key = start_conversation(env)
    env.post(text_payload("borrar mis datos", message_id="d1"))
    env.post(text_payload("no", message_id="d2"))
    assert env.sender.sent[-1][1] == msg.WHATSAPP_DELETE_CANCELLED
    assert env.store.recent_messages(key)  # Nada se borró.


def test_other_message_cancels_and_is_answered(env):
    key = start_conversation(env)
    env.post(text_payload("borrar mis datos", message_id="d1"))
    env.post(text_payload("¿Y el plazo?", message_id="d2"))
    assert env.sender.sent[-1][1].startswith("Requisitos")  # Respondió la pregunta.
    assert env.store.get_profile(key) is not None


def test_delete_messages_have_no_ai_notice_and_reuse_approved_text(env):
    for text in (msg.WHATSAPP_DELETE_CONFIRM, msg.WHATSAPP_DELETE_DONE, msg.WHATSAPP_DELETE_CANCELLED):
        assert msg.AI_NOTICE not in text
    web = (Path(__file__).parent.parent / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert msg.DELETE_CONFIRMATION in web  # Mismo texto aprobado que el botón web.


def test_privacy_policy_explains_both_improvements():
    html = (Path(__file__).parent.parent / "app" / "static" / "privacidad.html").read_text(encoding="utf-8")
    from app.config import Settings

    days = Settings.model_fields["history_retention_days"].default
    assert f"{days} días sin escribirle" in html
    assert "borrar mis datos" in html


# --- Avisos de estado y respuesta de Meta al enviar ----------------------------------------

import logging  # noqa: E402


def status_payload(status, errors=None, recipient=PHONE):
    item = {"id": "wamid.HBgMNTczMTIzNDU2Nzg5FQIAERgSQUJDREVGMTIzNDU2", "status": status,
            "timestamp": "1764270000", "recipient_id": recipient}
    if errors:
        item["errors"] = errors
    return {"entry": [{"changes": [{"field": "messages", "value": {"statuses": [item]}}]}]}


@pytest.mark.parametrize("status", ["sent", "delivered", "read"])
def test_status_updates_are_logged(env, caplog, status):
    with caplog.at_level(logging.INFO, logger="app.channels.whatsapp"):
        assert env.post(status_payload(status)).status_code == 200
    assert f"→ {status}" in caplog.text
    assert PHONE not in caplog.text and "5730…4567" in caplog.text
    assert env.sender.sent == []  # Un aviso de estado no se responde.


def test_failed_status_shows_meta_error_without_full_phone(env, caplog):
    error = {"code": 131030, "title": "Recipient phone number not in allowed list",
             "message": "Recipient phone number not in allowed list",
             "error_data": {"details": "Recipient phone number not in allowed list: Add recipient phone number to recipient list and try again."}}
    with caplog.at_level(logging.INFO, logger="app.channels.whatsapp"):
        env.post(status_payload("failed", [error]))
    assert "FALLÓ" in caplog.text and "código 131030" in caplog.text
    assert "Add recipient phone number" in caplog.text
    assert PHONE not in caplog.text


def test_send_response_is_checked(caplog):
    response = {"messaging_product": "whatsapp",
                "contacts": [{"input": PHONE, "wa_id": "5730012345678"}],
                "messages": [{"id": "wamid.ABCDEFGHIJKLMNOP", "message_status": "accepted"}]}
    with caplog.at_level(logging.INFO, logger="app.channels.whatsapp"):
        whatsapp.log_send_response(PHONE, response)
    assert "Meta aceptó el envío" in caplog.text and "accepted" in caplog.text
    assert "cambió el número de destino" in caplog.text
    assert PHONE not in caplog.text


def test_send_response_same_number_has_no_warning(caplog):
    response = {"contacts": [{"input": PHONE, "wa_id": PHONE}], "messages": [{"id": "wamid.X"}]}
    with caplog.at_level(logging.INFO, logger="app.channels.whatsapp"):
        whatsapp.log_send_response(PHONE, response)
    assert "cambió el número" not in caplog.text


@pytest.mark.parametrize("text,expected", [
    ("si", True), ("SI", True), ("Si", True), ("sí", True), ("SÍ", True), ("Sí.", True),
    ("no", False), ("NO", False), ("No", False),
])
def test_confirmation_accepts_yes_and_no_in_any_case_and_accent(text, expected):
    assert parse_yes_no(text) is expected


def test_whatsapp_menu_ends_with_delete_hint():
    assert msg.WHATSAPP_MENU.endswith("Para borrar tu conversación, escribe *borrar mis datos*.")
    assert "borrar mis datos" not in msg.WEB_MENU  # En la web hay un botón para eso.


# --- "borrar mis datos" cuando el historial no responde -------------------------------------

from app.storage.history import HistoryUnavailable  # noqa: E402


def test_delete_command_when_history_is_down_says_it_could_not_delete(env, monkeypatch):
    start_conversation(env)
    env.post(text_payload("borrar mis datos", message_id="d1"))

    def fail(user_key):
        raise HistoryUnavailable("caído")

    monkeypatch.setattr(env.store, "delete_user", fail)
    env.post(text_payload("sí", message_id="d2"))
    assert env.sender.sent[-1][1] == msg.DELETE_FAILED


def test_delete_command_is_not_offered_without_history(env, monkeypatch):
    start_conversation(env)
    monkeypatch.setattr(type(env.store), "available", False, raising=False)
    env.post(text_payload("borrar mis datos", message_id="d1"))
    assert env.sender.sent[-1][1] == msg.DELETE_FAILED
