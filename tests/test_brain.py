"""Pruebas del cerebro que NO llaman al modelo real (no gastan crédito
ni necesitan el .env). Usan un modelo falso con respuestas preparadas.

Ejecutar:
    python -m pytest
"""

import pytest

from app.brain.assistant import Assistant, build_user_message, parse_model_output
from app.brain.knowledge import KNOWLEDGE_FILES, build_system_prompt
from app.brain.llm_client import LLMError, LLMResult
from app.brain.messages import NOT_AVAILABLE_MESSAGE, TECHNICAL_ERROR_MESSAGE
from app.brain.schemas import Category, Channel, Route, StaffType


class FakeLLM:
    """Imita a LLMClient: devuelve un texto fijo o lanza un error."""

    model = "modelo-falso"

    def __init__(
        self, reply: str | None = None, error: Exception | None = None, finish_reason: str = "stop"
    ) -> None:
        self.reply = reply
        self.error = error
        self.finish_reason = finish_reason
        self.last_messages: list[dict[str, str]] = []

    def chat(self, messages: list[dict[str, str]]) -> LLMResult:
        self.last_messages = messages
        if self.error:
            raise self.error
        return LLMResult(
            text=self.reply or "", model=self.model, latency_ms=10,
            completion_tokens=1500, finish_reason=self.finish_reason,
        )


def block(**overrides: object) -> str:
    import json

    data = {
        "categoria_consulta": "vinculacion_y_nomina",
        "tema_especifico": "retiro de cesantías",
        "ruta_tomada": "autoservicio_kb",
        "requirio_escalamiento": False,
        "motivo_o_brecha": "",
        "fuente": "Vinculación_y_nomina_20260310.md → 2. Requisitos retiro de cesantías",
    }
    data.update(overrides)
    return f"<clasificacion>\n{json.dumps(data, ensure_ascii=False)}\n</clasificacion>"


# --- Conocimiento -----------------------------------------------------------

def test_system_prompt_includes_the_four_documents_and_both_instruction_files():
    prompt = build_system_prompt()
    for name in KNOWLEDGE_FILES:
        assert f'<documento nombre="{name}">' in prompt
    assert "Objetivo principal" in prompt  # instrucciones_bot.md
    assert "Formato de salida" in prompt  # formato_salida.md
    # El original de instrucciones NO se carga como conocimiento.
    assert "Instrucciones_Tono_Ejemplos_Restricciones.md" not in prompt
    # El aviso de IA ya no está en el prompt: lo agrega el código.
    assert "(ChatGPT)" not in prompt


def test_user_message_carries_context():
    msg = build_user_message("¿Hola?", Channel.WHATSAPP, StaffType.OPERATIVO)
    assert "canal: whatsapp" in msg
    assert "tipo_personal: operativo" in msg
    assert "sede: no indicada" in msg
    assert msg.endswith("¿Hola?")


# --- Separación de respuesta y clasificación ---------------------------------

def test_parse_valid_block():
    parsed = parse_model_output("Respuesta para el empleado.\n\n" + block())
    assert parsed.error is None
    assert parsed.text == "Respuesta para el empleado."
    assert parsed.classification.categoria_consulta == Category.VINCULACION_Y_NOMINA


def test_parse_json_inside_code_fence():
    raw = 'Texto.\n<clasificacion>\n```json\n' + block()[16:-17] + '\n```\n</clasificacion>'
    parsed = parse_model_output(raw)
    assert parsed.error is None
    assert parsed.text == "Texto."


def test_parse_missing_block():
    parsed = parse_model_output("Solo texto, sin bloque.")
    assert parsed.classification is None
    assert "no devolvió" in parsed.error
    assert parsed.text == "Solo texto, sin bloque."


def test_parse_invalid_json():
    parsed = parse_model_output("Texto.\n<clasificacion>{no es json}</clasificacion>")
    assert parsed.classification is None
    assert "JSON" in parsed.error
    assert parsed.text == "Texto."


def test_parse_invalid_enum_value():
    parsed = parse_model_output("Texto.\n" + block(categoria_consulta="nomina"))
    assert parsed.classification is None
    assert "categoria_consulta" in parsed.error


def test_source_line_is_removed_from_visible_text():
    raw = "Requisitos...\nFuente: Vinculación_y_nomina_20260310.md → X\n" + block()
    assert "Fuente" not in parse_model_output(raw).text


# --- Reglas que garantiza el código -----------------------------------------

def test_not_available_uses_exact_official_message():
    raw = "Entiendo tu duda. " + NOT_AVAILABLE_MESSAGE + " ¡Aquí estoy!\n" + block(
        categoria_consulta="fuera_de_alcance", ruta_tomada="no_disponible", fuente="algo"
    )
    reply = Assistant(llm=FakeLLM(raw)).answer("¿Salario mínimo?", Channel.WEB)
    assert reply.text == NOT_AVAILABLE_MESSAGE
    assert reply.classification.ruta_tomada == Route.NO_DISPONIBLE
    assert reply.classification.fuente == ""


def test_escalation_flag_matches_route():
    raw = "Contacta a Michell Román.\n" + block(ruta_tomada="escalado_gh", requirio_escalamiento=False)
    reply = Assistant(llm=FakeLLM(raw)).answer("Tengo un problema con mi caso de incapacidad", Channel.WEB)
    assert reply.classification.requirio_escalamiento is True


def test_model_cannot_use_menu_values():
    raw = "Texto.\n" + block(categoria_consulta="menu_saludo", ruta_tomada="menu")
    reply = Assistant(llm=FakeLLM(raw)).answer("¿Qué es una licencia remunerada?", Channel.WEB)
    assert reply.classification.categoria_consulta != Category.MENU_SALUDO
    assert reply.classification.ruta_tomada != Route.MENU


def test_missing_block_gets_fallback_classification_and_error():
    reply = Assistant(llm=FakeLLM("Texto sin bloque.")).answer("x", Channel.WEB)
    assert reply.text == "Texto sin bloque."
    assert reply.classification.tema_especifico == "sin clasificar"
    assert reply.errors


def test_llm_failure_returns_friendly_message():
    reply = Assistant(llm=FakeLLM(error=LLMError("sin conexión"))).answer("x", Channel.WEB)
    assert reply.text == TECHNICAL_ERROR_MESSAGE
    assert reply.errors == ["sin conexión"]


def test_assistant_sends_system_prompt_and_context():
    fake = FakeLLM("Texto.\n" + block())
    Assistant(llm=fake).answer("¿Cesantías?", Channel.WHATSAPP, StaffType.ADMINISTRATIVO)
    system, user = fake.last_messages
    assert system["role"] == "system" and "<documento" in system["content"]
    assert user["role"] == "user" and "canal: whatsapp" in user["content"]


@pytest.mark.parametrize("reason", ["length", "max_tokens"])
def test_truncated_answer_is_never_sent_to_the_employee(reason):
    # Respuesta cortada a la mitad, con el bloque de clasificación incompleto.
    raw = 'Para trasladarte a Colpensiones debes:\n1. Llevar mínimo 5 años\n<clasificacion>\n{"categoria_consulta": "vinc'
    reply = Assistant(llm=FakeLLM(raw, finish_reason=reason)).answer("¿Colpensiones?", Channel.WEB)
    assert reply.text == TECHNICAL_ERROR_MESSAGE
    assert "Colpensiones" not in reply.text
    assert "cortada por límite de tokens" in reply.errors[0]
    assert reply.classification.motivo_o_brecha == "respuesta cortada por límite de tokens"
    assert reply.completion_tokens == 1500  # Los datos de consumo se conservan para las métricas.


def test_truncated_even_if_block_looks_complete():
    reply = Assistant(llm=FakeLLM("Texto.\n" + block(), finish_reason="length")).answer("x", Channel.WEB)
    assert reply.text == TECHNICAL_ERROR_MESSAGE


@pytest.mark.parametrize("bad", ["", "   "])
def test_empty_answer_falls_back_to_technical_message(bad):
    reply = Assistant(llm=FakeLLM(bad + block())).answer("x", Channel.WEB)
    assert reply.text == TECHNICAL_ERROR_MESSAGE
