"""Formato por canal y aviso final de IA.

WhatsApp no muestra Markdown: usa *negrita* con un asterisco y no tiene
tablas. Aunque el prompt ya se lo pide al modelo, este archivo es la red de
seguridad: convierte tablas en listas, ** en *, títulos en negrita, enlaces
en texto plano y quita etiquetas HTML que vienen de los documentos (<u>, <br>).

La web sí muestra Markdown (con tablas); solo se limpian las etiquetas HTML
de los documentos. El chat web sanitiza el Markdown antes de mostrarlo (paso 9).

El aviso de IA se entrega aparte (campo `notice`): WhatsApp lo pega al final
del mensaje y la web lo muestra con un estilo propio.
"""

import re
from dataclasses import dataclass

from app.brain.messages import AI_NOTICE
from app.brain.schemas import Channel

WHATSAPP_MAX_CHARS = 4096  # Límite de WhatsApp Cloud API por mensaje.


@dataclass
class FormattedMessage:
    body: str
    notice: str | None = None

    @property
    def full_text(self) -> str:
        """Texto completo como lo recibe WhatsApp: respuesta + aviso."""
        return f"{self.body}\n\n{self.notice}" if self.notice else self.body


def format_reply(text: str, channel: Channel, show_ai_notice: bool) -> FormattedMessage:
    body = to_whatsapp(text) if channel == Channel.WHATSAPP else to_web(text)
    return FormattedMessage(body=body, notice=AI_NOTICE if show_ai_notice else None)


# --- Limpieza común ------------------------------------------------------------

_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_INLINE_TAG_RE = re.compile(r"</?(u|b|strong|i|em|span)\b[^>]*>", re.IGNORECASE)


def _clean_html(text: str) -> str:
    text = _BR_RE.sub("\n", text)
    return _INLINE_TAG_RE.sub("", text)


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def to_web(text: str) -> str:
    return _tidy(_clean_html(text))


# --- WhatsApp ----------------------------------------------------------------

_HTML_TABLE_RE = re.compile(r"<table\b.*?</table>", re.IGNORECASE | re.DOTALL)
_HTML_ROW_RE = re.compile(r"<tr\b.*?</tr>", re.IGNORECASE | re.DOTALL)
_HTML_CELL_RE = re.compile(r"<t([hd])\b[^>]*>(.*?)</t[hd]>", re.IGNORECASE | re.DOTALL)
_TABLE_SEPARATOR_RE = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")


def _rows_to_list(header: list[str], rows: list[list[str]]) -> str:
    """Convierte las filas de una tabla en viñetas legibles en WhatsApp."""
    blocks = []
    for row in rows:
        cells = [c.strip() for c in row]
        if not any(cells):
            continue
        first, rest = cells[0], cells[1:]
        if len(cells) == 2:
            blocks.append(f"- *{first}*: {rest[0]}" if first else f"- {rest[0]}")
            continue
        lines = [f"*{first}*"] if first else []
        for i, value in enumerate(rest, start=1):
            if value:
                label = header[i].strip() if i < len(header) and header[i].strip() else ""
                lines.append(f"- {label}: {value}" if label else f"- {value}")
        blocks.append("\n".join(lines))
    # Tablas de 2 columnas: una viñeta por fila. Si no, un bloque por fila.
    separator = "\n" if all(b.startswith("- ") for b in blocks) else "\n\n"
    return separator.join(blocks)


def _split_cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [cell.strip() for cell in line.split("|")]


def _markdown_tables_to_lists(text: str) -> str:
    out: list[str] = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        is_table = (
            lines[i].strip().startswith("|")
            and i + 1 < len(lines)
            and _TABLE_SEPARATOR_RE.match(lines[i + 1].strip())
        )
        if not is_table:
            out.append(lines[i])
            i += 1
            continue
        header = _split_cells(lines[i])
        i += 2
        rows = []
        while i < len(lines) and lines[i].strip().startswith("|"):
            rows.append(_split_cells(lines[i]))
            i += 1
        out.append(_rows_to_list(header, rows))
    return "\n".join(out)


def _html_tables_to_lists(text: str) -> str:
    def convert(match: re.Match[str]) -> str:
        header: list[str] = []
        rows: list[list[str]] = []
        for row in _HTML_ROW_RE.findall(match.group(0)):
            cells = _HTML_CELL_RE.findall(row)
            values = [re.sub(r"<[^>]+>", "", v).strip() for _, v in cells]
            if cells and all(kind.lower() == "h" for kind, _ in cells) and not header:
                header = values
            else:
                rows.append(values)
        return "\n" + _rows_to_list(header, rows) + "\n"

    return _HTML_TABLE_RE.sub(convert, text)


def to_whatsapp(text: str) -> str:
    text = _html_tables_to_lists(text)
    text = _clean_html(text)
    text = _markdown_tables_to_lists(text)
    # Viñetas "* " o "• " → "- " (antes de convertir la negrita).
    text = re.sub(r"(?m)^(\s*)[*•]\s+", r"\1- ", text)
    # Títulos "# Título" → "*Título*".
    text = re.sub(r"(?m)^#{1,6}\s+(.+?)\s*#*$", lambda m: f"*{m.group(1).replace('*', '')}*", text)
    # Negrita Markdown → negrita WhatsApp.
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    text = re.sub(r"__(.+?)__", r"*\1*", text)
    text = re.sub(r"\*{2,}", "*", text)
    # Enlaces [texto](url) → "texto: url" (WhatsApp no tiene enlaces con texto).
    text = re.sub(
        r"\[([^\]]+)\]\((\S+?)\)",
        lambda m: m.group(2) if m.group(1).strip() == m.group(2) else f"{m.group(1)}: {m.group(2)}",
        text,
    )
    # Líneas separadoras "---".
    text = re.sub(r"(?m)^\s*([-*_])\1{2,}\s*$", "", text)
    return _tidy(text)


def split_for_whatsapp(text: str, limit: int = WHATSAPP_MAX_CHARS) -> list[str]:
    """Parte un texto largo en mensajes de máximo `limit` caracteres, cortando
    preferiblemente entre párrafos, luego entre líneas y, solo si no hay otra
    opción, en medio de una línea."""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    current = ""
    for paragraph in text.split("\n\n"):
        pieces = [paragraph] if len(paragraph) <= limit else _split_long(paragraph, limit)
        for piece in pieces:
            candidate = f"{current}\n\n{piece}" if current else piece
            if len(candidate) <= limit:
                current = candidate
            else:
                parts.append(current)
                current = piece
    if current:
        parts.append(current)
    return parts


def _split_long(paragraph: str, limit: int) -> list[str]:
    pieces: list[str] = []
    current = ""
    for line in paragraph.split("\n"):
        while len(line) > limit:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(line[:limit])
            line = line[limit:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) <= limit:
            current = candidate
        else:
            pieces.append(current)
            current = line
    if current:
        pieces.append(current)
    return pieces
