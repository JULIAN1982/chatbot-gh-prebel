"""Pruebas del enrutador (sin modelo real)."""

import pytest

from app.brain import messages as msg
from app.brain.assistant import Assistant
from app.brain.knowledge import KNOWLEDGE_DIR, KNOWLEDGE_FILES
from app.brain.llm_client import LLMError
from app.brain.router import (
    CEDULA_MASK,
    PHONE_MASK,
    Pending,
    mask_personal_data,
    parse_site,
    parse_staff_type,
    route,
)
from app.brain.schemas import Category, Channel, Route, Site, StaffType
from app.storage.history import HistoryStore
from tests.test_brain import FakeLLM, block

SALT = "sal-de-prueba"


# --- Enmascarado -------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "Mi cédula es 1036123456",
    "mi cc 1.036.123.456 por favor",
    "CC 43123456",
])
def test_masks_cedulas(text):
    masked = mask_personal_data(text)
    assert CEDULA_MASK in masked
    assert not any(ch.isdigit() for ch in masked)


@pytest.mark.parametrize("text", ["Llámame al 3001234567", "mi cel es 300 123 4567", "+57 300-123-4567"])
def test_masks_phones(text):
    masked = mask_personal_data(text)
    assert PHONE_MASK in masked
    assert "4567" not in masked


@pytest.mark.parametrize("text", [
    "¿El crédito de $5.000.000 a cuántos meses?",
    "Me prestaron 3.000.000 pesos",
    "¿Cuántos días tengo desde el 2026-11-27?",
    "Tengo 2 hijos de 10 y 12 años, en 2026",
])
def test_does_not_mask_money_dates_or_small_numbers(text):
    assert mask_personal_data(text) == text


# --- Respuestas a las preguntas de perfil ------------------------------------

def test_parse_staff_type_and_site():
    assert parse_staff_type("1") == StaffType.OPERATIVO
    assert parse_staff_type("Soy administrativa") == StaffType.ADMINISTRATIVO
    assert parse_staff_type("Impulso y Mercadeo") == StaffType.IMPULSO_Y_MERCADO
    assert parse_staff_type("¿Cómo retiro cesantías?") is None
    assert parse_site("4") == Site.FUERA_DE_SEDE
    assert parse_site("trabajo en la sede Rionegro") == Site.RIONEGRO
    assert parse_site("comercial") == Site.COMERCIAL


# --- Reglas del enrutador ----------------------------------------------------

@pytest.mark.parametrize("text", ["hola", "Hola!", "buenos días", "menú", "MENU", "Hola, ¿qué tal?"])
def test_greeting_and_menu(text):
    decision = route(text, Channel.WHATSAPP)
    assert decision.text == msg.WHATSAPP_MENU
    assert decision.classification.categoria_consulta == Category.MENU_SALUDO
    assert decision.classification.ruta_tomada == Route.MENU
    assert decision.show_ai_notice is False


def test_web_menu_has_quick_actions():
    decision = route("hola", Channel.WEB)
    assert decision.text == msg.WEB_MENU
    assert decision.quick_actions == msg.QUICK_ACTIONS


def test_greeting_with_question_goes_to_model():
    assert route("Hola, ¿cómo retiro mis cesantías?", Channel.WEB) is None


@pytest.mark.parametrize("text,expected", [
    ("1", msg.PAYROLL_TOPICS), ("Nómina", msg.PAYROLL_TOPICS),
    ("2", msg.CREDIT_TOPICS), ("Créditos", msg.CREDIT_TOPICS),
    ("3", msg.BENEFIT_TOPICS), ("Auxilios", msg.BENEFIT_TOPICS),
])
def test_menu_options_and_quick_actions(text, expected):
    decision = route(text, Channel.WHATSAPP)
    assert decision.text == expected
    assert decision.classification.ruta_tomada == Route.MENU


@pytest.mark.parametrize("text", [
    "quiero hablar con alguien", "Hablar con alguien", "asesor", "ASESOR", "necesito un asesor", "5",
])
def test_handoff(text):
    decision = route(text, Channel.WHATSAPP, StaffType.OPERATIVO)
    assert decision.classification.categoria_consulta == Category.ESCALAMIENTO_GH
    assert decision.classification.ruta_tomada == Route.ESCALADO_GH
    assert decision.classification.requirio_escalamiento is True
    assert "Yasmín Yepes" in decision.text and "Angela Quintero" in decision.text
    assert "Shirley" not in decision.text  # Solo los contactos de su nómina.
    assert "Stefanny Pulgarín" in decision.text


def test_handoff_without_staff_type_lists_all_payrolls():
    text = route("quiero hablar con alguien", Channel.WEB).text
    for name in ("Yasmín Yepes", "Lucía Mejía", "Shirley Silgado", "Stefanny Pulgarín"):
        assert name in text


def test_handoff_includes_bp_when_site_is_known():
    text = route("asesor", Channel.WEB, StaffType.ADMINISTRATIVO, Site.RIONEGRO).text
    assert "Nathalia León" in text


@pytest.mark.parametrize("text", [
    "¿Qué es la doble asesoría de Colpensiones?",
    "¿Con quién hablo para pedir un certificado laboral?",
])
def test_questions_that_look_like_handoff_go_to_model(text):
    assert route(text, Channel.WEB) is None


def test_my_bp_uses_site_or_asks_for_it():
    assert "Laura Jaramillo" in route("Mi BP", Channel.WEB, site=Site.FUERA_DE_SEDE).text
    assert "Nathalia León" in route("4", Channel.WHATSAPP, site=Site.PRODUCTORA).text
    ask = route("Mi BP", Channel.WHATSAPP)
    assert ask.text == msg.ASK_SITE and ask.pending == Pending.SITE
    assert ask.show_ai_notice is False


@pytest.mark.parametrize("text", ["¿cuánto gano?", "Cuánto me pagan", "¿Cuál es mi salario?",
                                  "necesito mi desprendible de pago", "colilla de pago", "ver mis datos personales"])
def test_sensitive_data_goes_to_intranet(text):
    decision = route(text, Channel.WEB, intranet_url="https://intranet.test")
    assert decision.classification.categoria_consulta == Category.INTRANET_DATOS_SENSIBLES
    assert decision.classification.ruta_tomada == Route.REDIRIGIDO_INTRANET
    assert "https://intranet.test" in decision.text


@pytest.mark.parametrize("text", [
    "¿Cómo actualizo mis datos personales?",
    "¿Mi salario se ve afectado por una incapacidad?",
    "¿Dónde consulto mis días de vacaciones?",  # Caso vacaciones_impulso del banco.
    "¿Cuántos días de vacaciones tengo derecho?",
])
def test_these_questions_go_to_model(text):
    assert route(text, Channel.WEB) is None


def test_vacation_balance_says_where_to_check_by_staff_type():
    decision = route("¿Cuántos días de vacaciones me quedan?", Channel.WEB, StaffType.IMPULSO_Y_MERCADO)
    assert "linda.salamanca@prebel.com.co" in decision.text
    assert "Prebelnet" not in decision.text
    assert decision.classification.categoria_consulta == Category.VINCULACION_Y_NOMINA
    assert decision.classification.ruta_tomada == Route.AUTOSERVICIO_KB
    # Sin tipo de personal, muestra las tres nóminas.
    all_text = route("cuantos dias de vacaciones me quedan", Channel.WEB).text
    assert "Prebelnet" in all_text and "linda.salamanca" in all_text and "jefes" in all_text


def test_texts_copied_from_documents_are_identical():
    """Si Gestión Humana cambia los documentos, esta prueba avisa."""
    docs = " ".join(
        " ".join((KNOWLEDGE_DIR / name).read_text(encoding="utf-8-sig").split()) for name in KNOWLEDGE_FILES
    )
    copied = [*msg.BP_BY_SITE.values(), *msg.VACATION_BALANCE_BY_STAFF.values()]
    for text in copied:
        assert " ".join(text.split()) in docs, text
    # Los correos y celulares de la derivación también deben estar en los documentos.
    import re
    for contact in re.findall(r"[\w.]+@[\w.]+|\b3\d{9}\b", msg.handoff_message(None, None)):
        assert contact.lower() in docs.lower(), contact


# --- El cerebro con enrutador -------------------------------------------------

def make(tmp_path, reply="Respuesta.\n" + block(), **kwargs):
    store = HistoryStore(tmp_path / "h.db")
    fake = FakeLLM(reply, **kwargs)
    return Assistant(llm=fake, history=store, user_id_salt=SALT, intranet_url="https://intranet.test"), fake, store


def test_router_does_not_call_the_model(tmp_path):
    assistant, fake, _ = make(tmp_path)
    reply = assistant.answer("hola", Channel.WEB, StaffType.OPERATIVO, Site.PRODUCTORA, user_id="s1")
    assert reply.handled_by == "router" and fake.last_messages == []
    assert reply.show_ai_notice is False


def test_handoff_works_even_if_model_is_down(tmp_path):
    assistant, _, _ = make(tmp_path, error=LLMError("caído"))
    reply = assistant.answer("asesor", Channel.WEB, StaffType.ADMINISTRATIVO, user_id="s1")
    assert "Shirley Silgado" in reply.text and not reply.errors


def test_masked_question_reaches_model_and_history(tmp_path):
    assistant, fake, store = make(tmp_path)
    reply = assistant.answer(
        "Mi cédula es 1036123456, ¿cómo pido un certificado?", Channel.WEB, StaffType.OPERATIVO, user_id="s1"
    )
    assert reply.masked_question == "Mi cédula es [cédula oculta], ¿cómo pido un certificado?"
    assert "1036123456" not in fake.last_messages[-1]["content"]
    assert "1036123456" not in str(store.recent_messages(reply.user_key))


def test_whatsapp_asks_staff_type_first_then_answers_original_question(tmp_path):
    assistant, fake, store = make(tmp_path)
    first = assistant.answer("¿Cómo retiro cesantías?", Channel.WHATSAPP, user_id="573001234567")
    assert msg.ASK_STAFF_TYPE in first.text and msg.WELCOME in first.text
    assert fake.last_messages == []

    second = assistant.answer("2", Channel.WHATSAPP, user_id="573001234567")
    assert second.staff_type == StaffType.IMPULSO_Y_MERCADO
    assert second.handled_by == "model"
    assert fake.last_messages[-1]["content"].endswith("¿Cómo retiro cesantías?")
    assert "tipo_personal: impulso_y_mercado" in fake.last_messages[-1]["content"]


def test_whatsapp_asks_staff_type_only_once(tmp_path):
    assistant, fake, _ = make(tmp_path)
    assistant.answer("hola", Channel.WHATSAPP, user_id="57300")
    # No responde con una opción: se atiende su mensaje y no se vuelve a preguntar.
    reply = assistant.answer("¿Qué es una licencia remunerada?", Channel.WHATSAPP, user_id="57300")
    assert reply.handled_by == "model" and reply.staff_type is None
    again = assistant.answer("¿Y la no remunerada?", Channel.WHATSAPP, user_id="57300")
    assert again.handled_by == "model"


def test_whatsapp_my_bp_asks_site_then_answers(tmp_path):
    assistant, _, store = make(tmp_path)
    assistant.answer("hola", Channel.WHATSAPP, user_id="57300")
    assistant.answer("3", Channel.WHATSAPP, user_id="57300")  # Administrativo → muestra el menú.
    ask = assistant.answer("4", Channel.WHATSAPP, user_id="57300")  # Opción 4: Mi BP
    assert ask.text == msg.ASK_SITE
    reply = assistant.answer("Comercial", Channel.WHATSAPP, user_id="57300")
    assert "Laura Jaramillo" in reply.text
    assert reply.site == Site.COMERCIAL
    assert store.get_profile(reply.user_key).site == Site.COMERCIAL


def test_menu_is_not_saved_in_history(tmp_path):
    assistant, _, store = make(tmp_path)
    reply = assistant.answer("menú", Channel.WEB, StaffType.OPERATIVO, user_id="s1")
    assert store.recent_messages(reply.user_key) == []


# --- Practicantes --------------------------------------------------------------

def test_practicante_is_a_staff_type_option():
    assert "4. Practicante" in msg.ASK_STAFF_TYPE
    assert parse_staff_type("4") == StaffType.PRACTICANTE
    assert parse_staff_type("Soy practicante") == StaffType.PRACTICANTE


def test_practicante_handoff_shows_payroll_contact_only():
    text = route("asesor", Channel.WEB, StaffType.PRACTICANTE).text
    assert "Lucía Mejía" in text and "Stefanny Pulgarín" in text
    assert "Michell" not in text and "Angela" not in text


def test_practicante_vacation_balance_goes_to_model():
    assert route("¿Cuántos días de vacaciones me quedan?", Channel.WEB, StaffType.PRACTICANTE) is None


def test_approved_text_details():
    assert msg.sensitive_data_message("https://intranet.test").count("https://intranet.test.\n") == 1
    assert msg.handoff_message(StaffType.OPERATIVO, None).endswith("Si necesitas más detalles, aquí estoy para ayudarte.")
    assert "Personal practicante:" in msg.handoff_message(None, None)
