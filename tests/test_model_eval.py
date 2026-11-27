"""Pruebas del evaluador del banco de preguntas (sin llamar al modelo)."""

from app.brain.assistant import AssistantReply
from app.brain.schemas import Category, Classification, Route, Site, StaffType
from scripts.model_eval import evaluate, load_bank, normalize


def reply(text: str, ruta: str = "autoservicio_kb", categoria: str = "vinculacion_y_nomina",
          motivo: str = "", errors: list[str] | None = None) -> AssistantReply:
    return AssistantReply(
        text=text,
        classification=Classification(
            categoria_consulta=categoria, ruta_tomada=ruta, motivo_o_brecha=motivo
        ),
        errors=errors or [],
    )


def test_bank_is_valid():
    questions = load_bank()
    assert len(questions) >= 30
    for q in questions:
        for value in q.get("ruta_esperada", []):
            Route(value)
        for value in q.get("categoria_esperada", []):
            Category(value)
        if q.get("tipo_personal"):
            StaffType(q["tipo_personal"])
        if q.get("sede"):
            Site(q["sede"])
        assert q.get("canal", "web") in ("web", "whatsapp")


def test_bank_includes_incapacity_contexts_case():
    ids = {q["id"] for q in load_bank()}
    assert "incapacidad_plazos_contextos" in ids


def test_normalize_ignores_accents_case_and_bold():
    assert normalize("*5 Días  Hábiles*") == "5 dias habiles"


def test_passing_answer():
    q = {"id": "x", "ruta_esperada": ["autoservicio_kb"], "debe_contener": ["5 días hábiles"]}
    assert evaluate(q, reply("Tienes *5 dias habiles*.")).passed


def test_detects_missing_text_wrong_route_and_errors():
    q = {"id": "x", "ruta_esperada": ["no_disponible"], "debe_contener": ["332.000"]}
    ev = evaluate(q, reply("Otro texto", errors=["falló"]))
    names = {c.name for c in ev.failures}
    assert names == {"sin_errores", "ruta", "debe_contener"}


def test_contradiction_in_motivo_is_flagged():
    q = {"id": "x", "motivo_no_debe_contener": ["contradic"]}
    ev = evaluate(q, reply("Texto", motivo="Documentos se contradicen: plazo"))
    assert [c.name for c in ev.failures] == ["motivo_no_debe_contener"]


def test_whatsapp_format_checks():
    q = {"id": "x", "canal": "whatsapp"}
    ev = evaluate(q, reply("## Título\n**negrita**\n| a | b |\n|---|---|"))
    names = {c.name for c in ev.failures}
    assert {"whatsapp_sin_tablas", "whatsapp_negrita_un_asterisco", "whatsapp_sin_encabezados"} <= names


def test_model_must_not_write_the_ai_notice():
    ev = evaluate({"id": "x"}, reply("Respuesta. Este chatbot ... puede cometer errores."))
    assert not ev.passed
