"""Pruebas del formato por canal y del aviso de IA (sin modelo real)."""

import pytest

from app.brain import messages as msg
from app.brain.assistant import Assistant
from app.brain.formatter import WHATSAPP_MAX_CHARS, format_reply, split_for_whatsapp, to_web, to_whatsapp
from app.brain.llm_client import LLMError
from app.brain.schemas import Channel, Site, StaffType
from tests.test_brain import FakeLLM, block

TABLE = (
    "Estos son los montos:\n\n"
    "| Nivel | Monto | Requisito |\n"
    "|---|---|---|\n"
    "| Pregrado | $1.000.000 | Promedio 3.5 |\n"
    "| Posgrado | $2.000.000 | |\n\n"
    "Si necesitas más detalles, aquí estoy para ayudarte."
)


# --- WhatsApp ------------------------------------------------------------------

def test_whatsapp_turns_tables_into_lists():
    out = to_whatsapp(TABLE)
    assert "|" not in out
    assert "*Pregrado*\n- Monto: $1.000.000\n- Requisito: Promedio 3.5" in out
    assert "*Posgrado*\n- Monto: $2.000.000" in out
    assert out.endswith("aquí estoy para ayudarte.")


def test_whatsapp_two_column_table_is_one_bullet_per_row():
    out = to_whatsapp("| Nómina | Dónde |\n|:--|:--|\n| Administrativa | Prebelnet |\n| Operativa | Jefes |")
    assert out == "- *Administrativa*: Prebelnet\n- *Operativa*: Jefes"


def test_whatsapp_turns_html_tables_from_documents_into_lists():
    html = "<table><thead><tr><th>Nómina</th><th>Días</th></tr></thead><tbody>" \
           "<tr><td>Administrativa</td><td>En la <u>Prebelnet</u></td></tr></tbody></table>"
    assert to_whatsapp(html) == "- *Administrativa*: En la Prebelnet"


@pytest.mark.parametrize("raw,expected", [
    ("**Requisitos:**", "*Requisitos:*"),
    ("__Importante__", "*Importante*"),
    ("## Retiro de cesantías", "*Retiro de cesantías*"),
    ("### **Paso 1**", "*Paso 1*"),
    ("* Carta firmada\n* Promesa de compraventa", "- Carta firmada\n- Promesa de compraventa"),
    ("• Carta firmada", "- Carta firmada"),
    ("Escribe a <u>lucia.mejias@prebel.com.co</u>", "Escribe a lucia.mejias@prebel.com.co"),
    ("Línea 1<br/>Línea 2", "Línea 1\nLínea 2"),
    ("[Formulario](https://forms.office.com/x)", "Formulario: https://forms.office.com/x"),
    ("Antes\n\n---\n\nDespués", "Antes\n\nDespués"),
])
def test_whatsapp_markdown_cleanup(raw, expected):
    assert to_whatsapp(raw) == expected


def test_whatsapp_keeps_single_asterisk_bold_and_numbers():
    text = "1. Envía la *carta firmada*\n2. Adjunta la promesa"
    assert to_whatsapp(text) == text


def test_router_texts_survive_whatsapp_format_unchanged():
    for text in (msg.WHATSAPP_MENU, msg.ASK_STAFF_TYPE, msg.ASK_SITE, msg.PAYROLL_TOPICS,
                 msg.handoff_message(None, None)):
        assert to_whatsapp(text) == text


# --- Web -------------------------------------------------------------------------

def test_web_keeps_markdown_and_tables_but_removes_document_html():
    assert to_web(TABLE) == TABLE
    assert to_web("**Hola** <u>correo@prebel.com.co</u>") == "**Hola** correo@prebel.com.co"


# --- Aviso de IA -----------------------------------------------------------------

def test_notice_is_separate_and_exact():
    formatted = format_reply("Respuesta.", Channel.WHATSAPP, show_ai_notice=True)
    assert formatted.notice == msg.AI_NOTICE
    assert formatted.full_text == f"Respuesta.\n\n{msg.AI_NOTICE}"
    assert format_reply("Menú", Channel.WEB, show_ai_notice=False).notice is None


def test_model_answer_gets_notice():
    reply = Assistant(llm=FakeLLM("**Requisitos:** carta.\n" + block())).answer("¿Cesantías?", Channel.WHATSAPP)
    assert reply.text == "*Requisitos:* carta."
    assert reply.notice == msg.AI_NOTICE
    assert reply.full_text.endswith(msg.AI_NOTICE)


def test_menu_has_no_notice():
    reply = Assistant(llm=FakeLLM("x")).answer("hola", Channel.WHATSAPP)
    assert reply.notice is None and reply.full_text == msg.WHATSAPP_MENU


def test_not_available_has_no_notice():
    raw = msg.NOT_AVAILABLE_MESSAGE + "\n" + block(categoria_consulta="fuera_de_alcance", ruta_tomada="no_disponible")
    reply = Assistant(llm=FakeLLM(raw)).answer("¿Salario mínimo?", Channel.WEB)
    assert reply.text == msg.NOT_AVAILABLE_MESSAGE and reply.notice is None


def test_technical_error_has_no_notice():
    reply = Assistant(llm=FakeLLM(error=LLMError("caído"))).answer("¿Cesantías?", Channel.WEB)
    assert reply.text == msg.TECHNICAL_ERROR_MESSAGE and reply.notice is None


@pytest.mark.parametrize("question,kwargs", [
    ("asesor", {"staff_type": StaffType.OPERATIVO}),
    ("Mi BP", {"site": Site.COMERCIAL}),
    ("¿Cuántos días de vacaciones me quedan?", {"staff_type": StaffType.OPERATIVO}),
    ("¿Cuánto gano?", {}),
])
def test_fixed_router_texts_have_no_notice(question, kwargs):
    reply = Assistant(llm=FakeLLM("x")).answer(question, Channel.WEB, **kwargs)
    assert reply.handled_by == "router"
    assert reply.notice is None and reply.show_ai_notice is False


# --- Límite de 4096 caracteres -------------------------------------------------

def test_short_text_is_one_message():
    assert split_for_whatsapp("Hola") == ["Hola"]


def test_long_text_is_split_between_paragraphs():
    paragraphs = [f"Párrafo {i}: " + "x" * 900 for i in range(10)]
    parts = split_for_whatsapp("\n\n".join(paragraphs))
    assert len(parts) > 1
    assert all(len(p) <= WHATSAPP_MAX_CHARS for p in parts)
    assert "\n\n".join(parts) == "\n\n".join(paragraphs)  # No se pierde nada.


def test_very_long_line_is_cut():
    parts = split_for_whatsapp("y" * 10000)
    assert all(len(p) <= WHATSAPP_MAX_CHARS for p in parts)
    assert "".join(parts) == "y" * 10000
