"""Enrutador: resuelve SIN llamar al modelo los casos que no lo necesitan.

- Saludo y menú ("hola", "menú", números del menú de WhatsApp, botones web).
- Derivación ("hablar con alguien", "asesor"): funciona aunque el modelo esté caído.
- Mi BP según la sede.
- Saldo exacto de días de vacaciones: dice dónde consultarlo según el tipo de
  personal (texto del documento). "¿Dónde consulto mis vacaciones?" y demás
  preguntas de vacaciones SÍ van al modelo.
- Datos sensibles (salario propio, desprendibles, datos personales) → intranet.
- Enmascarado de cédulas y teléfonos antes de guardar o enviar la pregunta.

Si ninguna regla aplica, devuelve None y la pregunta va al modelo.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from enum import StrEnum

from app.brain import messages as msg
from app.brain.schemas import Category, Channel, Classification, Route, Site, StaffType


class Pending(StrEnum):
    """Pregunta que el bot dejó abierta y espera respuesta en el siguiente mensaje."""

    STAFF_TYPE = "staff_type"
    SITE = "site"
    DELETE_CONFIRM = "delete_confirm"  # WhatsApp: "borrar mis datos" espera SÍ o NO.


@dataclass
class RouterDecision:
    text: str
    classification: Classification
    quick_actions: list[str] = field(default_factory=list)  # Botones (solo web).
    pending: Pending | None = None


# --- Normalización -------------------------------------------------------------

def normalize(text: str) -> str:
    """Minúsculas, sin tildes ni signos, espacios simples: "¿Menú?" → "menu"."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9ñ ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# --- Enmascarado de cédulas y teléfonos ----------------------------------------

CEDULA_MASK = "[cédula oculta]"
PHONE_MASK = "[teléfono oculto]"

# Números de 6 o más cifras, con o sin puntos, espacios o guiones (1.036.123.456,
# 300 123 4567, +57 3001234567).
_NUMBER_RE = re.compile(r"(?<![\w$.,])\+?\d[\d.\- ]{4,16}\d(?!\w)")
# Si el número es dinero, no se oculta ($ 5.000.000, 3.000.000 pesos).
_MONEY_AFTER_RE = re.compile(r"^\s*(pesos|cop|millones|mil|smlmv)\b", re.IGNORECASE)
# Fechas con guiones (2026-11-27, 27-11-2026) tampoco se ocultan.
_DATE_RE = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}-\d{4}")


def mask_personal_data(text: str) -> str:
    """Oculta cédulas y celulares. Deja años, cantidades pequeñas y dinero."""

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        digits = re.sub(r"\D", "", token)
        before = text[: match.start()].rstrip()
        if before.endswith("$") or _MONEY_AFTER_RE.match(text[match.end():]):
            return token
        if _DATE_RE.fullmatch(token.strip()):
            return token
        if (len(digits) == 10 and digits.startswith("3")) or (
            len(digits) == 12 and digits.startswith("573")
        ):
            return PHONE_MASK
        if 6 <= len(digits) <= 10:
            return CEDULA_MASK
        return token

    return _NUMBER_RE.sub(replace, text)


# --- Respuestas a las preguntas de perfil --------------------------------------

_STAFF_ANSWERS = {
    StaffType.OPERATIVO: {"1", "operativo", "operativa", "personal operativo", "nomina operativa"},
    StaffType.IMPULSO_Y_MERCADO: {
        "2", "impulso", "mercado", "mercadeo", "impulso y mercado", "impulso y mercadeo",
        "personal impulso y mercado", "nomina impulso y mercado", "impulso mercado",
    },
    StaffType.ADMINISTRATIVO: {"3", "administrativo", "administrativa", "personal administrativo", "nomina administrativa"},
    StaffType.PRACTICANTE: {"4", "practicante", "practicantes", "personal practicante", "aprendiz", "estudiante en practica"},
}
_SITE_ANSWERS = {
    Site.PRODUCTORA: {"1", "productora", "sede productora"},
    Site.COMERCIAL: {"2", "comercial", "sede comercial"},
    Site.RIONEGRO: {"3", "rionegro", "sede rionegro"},
    Site.FUERA_DE_SEDE: {"4", "fuera de sede", "fuera", "fuera de la sede"},
}


def _strip_filler(norm: str) -> str:
    return re.sub(r"^(soy|del|de|la|el|en|personal|sede|trabajo en|estoy en)\s+", "", norm).strip()


def parse_staff_type(text: str) -> StaffType | None:
    norm = normalize(text)
    for candidate in (norm, _strip_filler(norm)):
        for staff_type, answers in _STAFF_ANSWERS.items():
            if candidate in answers:
                return staff_type
    return None


def parse_site(text: str) -> Site | None:
    norm = normalize(text)
    for candidate in (norm, _strip_filler(norm), _strip_filler(_strip_filler(norm))):
        for site, answers in _SITE_ANSWERS.items():
            if candidate in answers:
                return site
    return None


# --- WhatsApp: "borrar mis datos" -------------------------------------------------

_DELETE_COMMAND_RE = re.compile(
    r"^(por favor |quiero |necesito )?(borrar|borra|borren|eliminar|elimina|eliminen|borrame|eliminame)"
    r" (mis datos|todos mis datos|mi informacion|mi conversacion|mi historial)( por favor)?$"
)
_YES = {"si", "si borrar", "si borra", "si por favor", "confirmo", "si confirmo", "dale", "si quiero"}
_NO = {"no", "no borrar", "cancelar", "cancela", "no gracias", "mejor no"}


def is_delete_command(text: str) -> bool:
    return bool(_DELETE_COMMAND_RE.match(normalize(text)))


def parse_yes_no(text: str) -> bool | None:
    """True = sí, False = no, None = no respondió ni sí ni no."""
    norm = normalize(text)
    if norm in _YES:
        return True
    if norm in _NO:
        return False
    return None


def _delete_reply(text: str, topic: str, pending: Pending | None = None) -> RouterDecision:
    return RouterDecision(
        text=text,
        classification=_classification(Category.MENU_SALUDO, Route.MENU, topic),
        pending=pending,
    )


def delete_confirm() -> RouterDecision:
    return _delete_reply(msg.WHATSAPP_DELETE_CONFIRM, "borrar mis datos: confirmación", Pending.DELETE_CONFIRM)


def delete_done() -> RouterDecision:
    return _delete_reply(msg.WHATSAPP_DELETE_DONE, "borrar mis datos: borrado")


def delete_failed() -> RouterDecision:
    return _delete_reply(msg.DELETE_FAILED, "borrar mis datos: historial no disponible")


def delete_cancelled() -> RouterDecision:
    return _delete_reply(msg.WHATSAPP_DELETE_CANCELLED, "borrar mis datos: cancelado")


# --- Reglas --------------------------------------------------------------------

_GREETING_WORDS = {
    "hola", "holi", "holis", "ola", "buenas", "buenos", "buen", "dia", "dias", "tardes",
    "noches", "hey", "saludos", "que", "tal", "como", "estas", "menu", "inicio",
    "opciones", "volver", "al", "ver", "el", "ayuda", "preb", "ia", "prebia",
}

_HANDOFF_RE = re.compile(
    r"\b(asesor|asesora|agente|humano)\b"
    r"|\bhablar con (alguien|una persona|gestion humana|nomina)\b"
    r"|\bcomunicarme con (alguien|una persona|gestion humana)\b"
    r"|\bcontactos? de gestion humana\b"
)
_HANDOFF_MAX_WORDS = 10  # Mensajes más largos son preguntas: van al modelo.

_VACATION_BALANCE_RE = re.compile(
    r"\bcuantos dias (de vacaciones )?(me quedan|tengo|llevo|me faltan|tengo disponibles|tengo pendientes)\b"
    r"|\bdias de vacaciones (me quedan|tengo|disponibles|pendientes)\b"
    r"|\b(saldo|balance) de (mis )?(dias de )?vacaciones\b"
)

_SENSITIVE_RULES = [
    (re.compile(r"\bcuanto (gano|me pagan)\b|\b(cual|cuanto) es mi (salario|sueldo)\b"
                r"|\b(ver|consultar|saber|conocer) mi (salario|sueldo)\b|^mi (salario|sueldo)$"),
     "salario propio"),
    (re.compile(r"\b(desprendible|desprendibles|colilla|colillas|volante de pago|comprobante de nomina)\b"),
     "desprendible de pago"),
    (re.compile(r"\b(mis|ver mis|consultar mis) datos personales\b"), "datos personales"),
]

_MENU_OPTIONS = {"1": "payroll", "2": "credits", "3": "benefits", "4": "bp", "5": "handoff"}
_QUICK_ACTION_INTENTS = {
    "nomina": "payroll", "vinculacion y nomina": "payroll",
    "creditos": "credits", "credito": "credits", "creditos y condiciones": "credits",
    "auxilios": "benefits", "auxilios y beneficios": "benefits", "beneficios": "benefits",
    "mi bp": "bp", "mi business partner": "bp", "bp": "bp", "business partner": "bp",
    "hablar con alguien": "handoff",
}


def _classification(category: Category, route: Route, topic: str, reason: str = "", source: str = "") -> Classification:
    return Classification(
        categoria_consulta=category,
        tema_especifico=topic,
        ruta_tomada=route,
        requirio_escalamiento=route == Route.ESCALADO_GH,
        motivo_o_brecha=reason,
        fuente=source,
    )


def _menu_reply(text: str, topic: str, channel: Channel, pending: Pending | None = None) -> RouterDecision:
    return RouterDecision(
        text=text,
        classification=_classification(Category.MENU_SALUDO, Route.MENU, topic),
        quick_actions=msg.QUICK_ACTIONS if channel == Channel.WEB and pending is None else [],
        pending=pending,
    )


def ask_staff_type(channel: Channel, first_contact: bool) -> RouterDecision:
    text = f"{msg.WELCOME}\n\n{msg.ASK_STAFF_TYPE}" if first_contact else msg.ASK_STAFF_TYPE
    return _menu_reply(text, "pregunta de tipo de personal", channel, Pending.STAFF_TYPE)


def _handoff(staff_type: StaffType | None, site: Site | None) -> RouterDecision:
    return RouterDecision(
        text=msg.handoff_message(staff_type, site),
        classification=_classification(
            Category.ESCALAMIENTO_GH, Route.ESCALADO_GH, "hablar con alguien",
            "el usuario pidió hablar con una persona de Gestión Humana",
        ),
    )


def _bp(channel: Channel, site: Site | None) -> RouterDecision:
    if site is None:
        return _menu_reply(msg.ASK_SITE, "pregunta de sede", channel, Pending.SITE)
    return RouterDecision(
        text=msg.bp_message(site),
        classification=_classification(
            Category.GLOSARIO_BP, Route.AUTOSERVICIO_KB, "mi business partner",
            source="Glosario_Business_Partner_20260922.md → Business Partner de Gestión Humana",
        ),
    )


def _intent(intent: str, channel: Channel, staff_type: StaffType | None, site: Site | None) -> RouterDecision:
    if intent == "payroll":
        return _menu_reply(msg.PAYROLL_TOPICS, "acceso rápido: vinculación y nómina", channel)
    if intent == "credits":
        return _menu_reply(msg.CREDIT_TOPICS, "acceso rápido: créditos", channel)
    if intent == "benefits":
        return _menu_reply(msg.BENEFIT_TOPICS, "acceso rápido: auxilios y beneficios", channel)
    if intent == "bp":
        return _bp(channel, site)
    return _handoff(staff_type, site)


def route(
    text: str,
    channel: Channel,
    staff_type: StaffType | None = None,
    site: Site | None = None,
    intranet_url: str = "",
) -> RouterDecision | None:
    """Devuelve la respuesta del enrutador, o None si la pregunta va al modelo.

    `text` debe venir ya enmascarado (mask_personal_data).
    """
    norm = normalize(text)
    words = norm.split()

    # 1. Saludo o menú, sin ninguna pregunta (cualquier palabra extra → modelo).
    if not words or all(w in _GREETING_WORDS for w in words):
        menu = msg.WHATSAPP_MENU if channel == Channel.WHATSAPP else msg.WEB_MENU
        return _menu_reply(menu, "saludo y menú", channel)

    # 2. Opción del menú (número) o botón de acceso rápido.
    intent = _MENU_OPTIONS.get(norm) or _QUICK_ACTION_INTENTS.get(norm)
    if intent:
        return _intent(intent, channel, staff_type, site)

    # 3. Derivación a una persona.
    if _HANDOFF_RE.search(norm) and len(words) <= _HANDOFF_MAX_WORDS:
        return _handoff(staff_type, site)

    # 4. Saldo exacto de vacaciones (no "¿dónde consulto...?", que va al modelo).
    # Los documentos no dicen dónde lo consultan los practicantes: va al modelo.
    if (
        _VACATION_BALANCE_RE.search(norm)
        and "derecho" not in words
        and staff_type != StaffType.PRACTICANTE
    ):
        return RouterDecision(
            text=msg.vacation_balance_message(staff_type),
            classification=_classification(
                Category.VINCULACION_Y_NOMINA, Route.AUTOSERVICIO_KB, "saldo de vacaciones",
                source="Vinculación_y_nomina_20260310.md → 7. Dias de vacaciones",
            ),
        )

    # 5. Datos sensibles → intranet. "Actualizar mis datos" sí está en los documentos.
    if "actualiz" not in norm:
        for pattern, topic in _SENSITIVE_RULES:
            if pattern.search(norm):
                return RouterDecision(
                    text=msg.sensitive_data_message(intranet_url),
                    classification=_classification(
                        Category.INTRANET_DATOS_SENSIBLES, Route.REDIRIGIDO_INTRANET, topic,
                        "dato personal: se redirige a la intranet",
                    ),
                )

    return None
