"""Pruebas de la memoria (SQLite). Usan una base temporal y un modelo falso:
no tocan data/history.db ni gastan crédito.
"""

from datetime import datetime, timedelta

import pytest

from app.brain.assistant import Assistant
from app.brain.llm_client import LLMError
from app.brain.messages import TECHNICAL_ERROR_MESSAGE
from app.brain.schemas import Channel, Site, StaffType
from app.storage.history import COLOMBIA_TZ, HistoryStore
from app.storage.user_id import hash_user_id
from tests.test_brain import FakeLLM, block

SALT = "sal-de-prueba"


@pytest.fixture
def store(tmp_path):
    return HistoryStore(tmp_path / "history.db", max_messages=4)


# --- Huella anónima ----------------------------------------------------------

def test_hash_is_stable_and_hides_the_phone():
    key = hash_user_id("573001234567", SALT)
    assert key == hash_user_id(" 573001234567 ", SALT)
    assert "3001234567" not in key and len(key) == 64
    assert key != hash_user_id("573001234567", "otra-sal")


def test_hash_requires_salt_and_id():
    with pytest.raises(ValueError):
        hash_user_id("573001234567", "")
    with pytest.raises(ValueError):
        hash_user_id("  ", SALT)


# --- Perfil y recurrencia ----------------------------------------------------

def test_first_visit_is_not_returning(store):
    assert store.register_visit("u1").is_returning is False


def test_same_day_is_not_returning_but_next_day_is(store):
    morning = datetime(2026, 11, 27, 8, 0, tzinfo=COLOMBIA_TZ)
    store.register_visit("u1", when=morning)
    assert store.register_visit("u1", when=morning + timedelta(hours=10)).is_returning is False
    assert store.register_visit("u1", when=morning + timedelta(days=1)).is_returning is True


def test_profile_keeps_staff_type_and_site(store):
    store.register_visit("u1")
    store.update_profile("u1", staff_type=StaffType.OPERATIVO)
    store.update_profile("u1", site=Site.RIONEGRO)  # No borra el tipo de personal.
    profile = store.get_profile("u1")
    assert profile.staff_type == StaffType.OPERATIVO
    assert profile.site == Site.RIONEGRO


# --- Mensajes ----------------------------------------------------------------

def test_keeps_only_the_last_messages(store):
    store.register_visit("u1")
    for i in range(3):
        store.add_exchange("u1", f"pregunta {i}", f"respuesta {i}")
    messages = store.recent_messages("u1")
    assert [m["content"] for m in messages] == ["pregunta 1", "respuesta 1", "pregunta 2", "respuesta 2"]


def test_users_do_not_see_each_other(store):
    store.register_visit("u1")
    store.register_visit("u2")
    store.add_exchange("u1", "pregunta de u1", "respuesta")
    assert store.recent_messages("u2") == []


def test_delete_user_removes_everything(store):
    store.register_visit("u1")
    store.add_exchange("u1", "p", "r")
    assert store.delete_user("u1") is True
    assert store.get_profile("u1") is None
    assert store.recent_messages("u1") == []
    assert store.delete_user("u1") is False
    # Si vuelve, empieza de cero.
    assert store.register_visit("u1").is_returning is False


# --- El cerebro con memoria --------------------------------------------------

def make_assistant(store, reply="Respuesta.\n" + block(), **kwargs):
    fake = FakeLLM(reply, **kwargs)
    return Assistant(llm=fake, history=store, user_id_salt=SALT), fake


def test_assistant_sends_history_after_system_prompt(store):
    assistant, fake = make_assistant(store)
    assistant.answer("¿Cómo retiro cesantías?", Channel.WEB, user_id="sesion-1")
    reply = assistant.answer("¿Y cuánto tarda?", Channel.WEB, user_id="sesion-1")

    system, past_q, past_a, current = fake.last_messages
    assert system["role"] == "system"
    assert past_q == {"role": "user", "content": "¿Cómo retiro cesantías?"}
    assert past_a == {"role": "assistant", "content": "Respuesta."}  # Sin el bloque JSON.
    assert "[Contexto]" in current["content"] and current["content"].endswith("¿Y cuánto tarda?")
    assert "[Contexto]" not in past_q["content"]  # El contexto no se guarda en el historial.
    assert reply.history_messages == 2


def test_assistant_remembers_staff_type_and_site(store):
    assistant, fake = make_assistant(store)
    assistant.answer("¿Cómo pido un certificado?", Channel.WEB, StaffType.ADMINISTRATIVO, Site.COMERCIAL, user_id="s1")
    reply = assistant.answer("¿Y cuánto tarda?", Channel.WEB, user_id="s1")
    assert reply.staff_type == StaffType.ADMINISTRATIVO
    assert reply.site == Site.COMERCIAL
    assert "tipo_personal: administrativo" in fake.last_messages[-1]["content"]
    assert "sede: comercial" in fake.last_messages[-1]["content"]


def test_reply_carries_anonymous_id_and_recurrence(store):
    assistant, _ = make_assistant(store)
    reply = assistant.answer("¿Cesantías?", Channel.WEB, user_id="573001234567")
    assert reply.user_key == hash_user_id("573001234567", SALT)
    assert reply.is_returning is False
    assert store.get_profile(reply.user_key) is not None


def test_failed_answers_are_not_remembered(store):
    assistant, _ = make_assistant(store, error=LLMError("sin conexión"))
    reply = assistant.answer("¿Cesantías?", Channel.WEB, user_id="s1")
    assert reply.text == TECHNICAL_ERROR_MESSAGE
    assert store.recent_messages(reply.user_key) == []
    assert reply.is_returning is False  # La visita sí cuenta (irá a las métricas).


def test_without_user_id_there_is_no_memory(store):
    assistant, fake = make_assistant(store)
    reply = assistant.answer("¿Cesantías?", Channel.WEB)
    assert reply.user_key is None and reply.is_returning is None
    assert len(fake.last_messages) == 2


# --- Borrado automático por inactividad ------------------------------------------------

def test_inactive_users_are_deleted_after_retention_days(tmp_path):
    store = HistoryStore(tmp_path / "h.db", retention_days=30)
    old = datetime(2026, 10, 1, 9, 0, tzinfo=COLOMBIA_TZ)
    store.register_visit("viejo", when=old)
    store.add_exchange("viejo", "p", "r")
    store.register_visit("activo", when=old + timedelta(days=20))
    store.add_exchange("activo", "p", "r")

    deleted = store.purge_inactive(now=old + timedelta(days=31))
    assert deleted == 1
    assert store.get_profile("viejo") is None and store.recent_messages("viejo") == []
    assert store.get_profile("activo") is not None and store.recent_messages("activo")


def test_user_coming_back_after_31_days_starts_from_zero(tmp_path):
    store = HistoryStore(tmp_path / "h.db", retention_days=30)
    old = datetime(2026, 10, 1, 9, 0, tzinfo=COLOMBIA_TZ)
    store.register_visit("u1", when=old)
    store.add_exchange("u1", "p", "r")
    store._last_purge = float("-inf")  # Forzar la revisión (normalmente es cada hora).
    visit = store.register_visit("u1", when=old + timedelta(days=31))
    assert visit.is_returning is False  # Ya no se recuerda: empieza de cero.
    assert store.recent_messages("u1") == []


def test_retention_zero_disables_automatic_deletion(tmp_path):
    store = HistoryStore(tmp_path / "h.db", retention_days=0)
    store.register_visit("u1", when=datetime(2020, 1, 1, tzinfo=COLOMBIA_TZ))
    assert store.purge_inactive() == 0
    assert store.get_profile("u1") is not None
