"""Revisa automáticamente una respuesta del bot contra lo esperado en el
banco de preguntas (tests/banco_preguntas.json).

Lo usa scripts/compare_models.py. Las comparaciones de texto ignoran
mayúsculas, tildes y asteriscos (negritas).
"""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.brain.assistant import AssistantReply
from app.config import PROJECT_ROOT

BANK_PATH = PROJECT_ROOT / "tests" / "banco_preguntas.json"

# Lo que NUNCA debe aparecer en el texto que escribe el modelo.
GLOBAL_FORBIDDEN = [
    "chatgpt",
    "[contexto]",
    "<clasificacion>",
    # El aviso final lo agrega el código, no el modelo.
    "puede cometer errores",
]


def normalize(text: str) -> str:
    """Minúsculas, sin tildes, sin asteriscos y con espacios simples."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("*", "")
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class Evaluation:
    question_id: str
    checks: list[Check] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if not c.passed]


def load_bank(path: Path = BANK_PATH) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    questions = data["preguntas"]
    ids = [q["id"] for q in questions]
    duplicated = {i for i in ids if ids.count(i) > 1}
    if duplicated:
        raise ValueError(f"IDs repetidos en el banco: {sorted(duplicated)}")
    return questions


def _whatsapp_format_checks(text: str) -> list[Check]:
    lines = text.splitlines()
    has_table = any(line.strip().startswith("|") for line in lines)
    has_double_bold = "**" in text
    has_heading = any(re.match(r"^\s*#{1,6}\s", line) for line in lines)
    return [
        Check("whatsapp_sin_tablas", not has_table, "tiene una tabla" if has_table else ""),
        Check("whatsapp_negrita_un_asterisco", not has_double_bold, "usa **" if has_double_bold else ""),
        Check("whatsapp_sin_encabezados", not has_heading, "usa encabezados #" if has_heading else ""),
    ]


def evaluate(question: dict[str, Any], reply: AssistantReply) -> Evaluation:
    """Aplica al resultado todas las revisiones que pide la pregunta."""
    ev = Evaluation(question["id"])
    text = normalize(reply.text)
    cls = reply.classification
    motivo = normalize(cls.motivo_o_brecha)

    ev.checks.append(Check("sin_errores", not reply.errors, "; ".join(reply.errors)))

    if expected := question.get("ruta_esperada"):
        ok = cls.ruta_tomada.value in expected
        ev.checks.append(Check("ruta", ok, f"obtuvo {cls.ruta_tomada.value}, esperaba {expected}"))

    if expected := question.get("categoria_esperada"):
        ok = cls.categoria_consulta.value in expected
        ev.checks.append(
            Check("categoria", ok, f"obtuvo {cls.categoria_consulta.value}, esperaba {expected}")
        )

    missing = [s for s in question.get("debe_contener", []) if normalize(s) not in text]
    if question.get("debe_contener"):
        ev.checks.append(Check("debe_contener", not missing, f"falta: {missing}"))

    if options := question.get("debe_contener_alguno"):
        ok = any(normalize(s) in text for s in options)
        ev.checks.append(Check("debe_contener_alguno", ok, f"no tiene ninguno de: {options}"))

    forbidden = question.get("no_debe_contener", []) + GLOBAL_FORBIDDEN
    found = [s for s in forbidden if normalize(s) in text]
    ev.checks.append(Check("no_debe_contener", not found, f"contiene: {found}"))

    if question.get("motivo_no_vacio"):
        ev.checks.append(Check("motivo_no_vacio", bool(motivo), "motivo_o_brecha vacío"))

    if bad := question.get("motivo_no_debe_contener"):
        found = [s for s in bad if normalize(s) in motivo]
        ev.checks.append(
            Check("motivo_no_debe_contener", not found, f"motivo dice: {cls.motivo_o_brecha!r}")
        )

    if question.get("canal", "web") == "whatsapp":
        ev.checks.extend(_whatsapp_format_checks(reply.text))

    # Detalle vacío cuando la revisión pasó.
    for check in ev.checks:
        if check.passed:
            check.detail = ""
    return ev
