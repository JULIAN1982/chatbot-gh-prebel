"""Carga las instrucciones del bot y los 4 documentos de conocimiento.

El resultado es el "system prompt": el texto fijo que el modelo recibe
antes de cada conversación. Se arma una sola vez al arrancar.

Orden (pensado para la caché de prompt a futuro: lo fijo va primero):
    1. prompts/instrucciones_bot.md   (reglas de tono, alcance y restricciones)
    2. prompts/formato_salida.md      (formato técnico: bloque de clasificación)
    3. Los 4 documentos de knowledge/
"""

from functools import lru_cache
from pathlib import Path

from app.config import PROJECT_ROOT

PROMPTS_DIR = PROJECT_ROOT / "prompts"
KNOWLEDGE_DIR = PROJECT_ROOT / "knowledge"

INSTRUCTION_FILES = ("instrucciones_bot.md", "formato_salida.md")

# Los ÚNICOS documentos que el bot usa como conocimiento.
# (El original Instrucciones_Tono_Ejemplos_Restricciones.md NO se carga.)
KNOWLEDGE_FILES = (
    "Auxilios_y_beneficios_Prebel_20260310.md",
    "Creditos_Prebel_20260310.md",
    "Vinculación_y_nomina_20260310.md",
    "Glosario_Business_Partner_20260922.md",
)


class KnowledgeError(Exception):
    """Falta un archivo de instrucciones o de conocimiento."""


def _read(path: Path) -> str:
    if not path.is_file():
        raise KnowledgeError(f"No se encontró el archivo: {path}")
    # utf-8-sig ignora la marca BOM que a veces agregan los editores de Windows.
    return path.read_text(encoding="utf-8-sig").strip()


@lru_cache
def build_system_prompt() -> str:
    """Devuelve el system prompt completo (instrucciones + documentos)."""
    parts = [_read(PROMPTS_DIR / name) for name in INSTRUCTION_FILES]

    parts.append(
        "Documentos de conocimiento\n"
        "Estos son los cuatro documentos cargados. Responde únicamente con su contenido."
    )
    for name in KNOWLEDGE_FILES:
        content = _read(KNOWLEDGE_DIR / name)
        parts.append(f'<documento nombre="{name}">\n{content}\n</documento>')

    return "\n\n---\n\n".join(parts)
