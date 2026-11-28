"""Textos fijos que el bot envía sin pasar por el modelo.

Cualquier texto nuevo aquí debe aprobarlo el usuario antes de usarse
en la demo. Los textos marcados como APROBADO ya los revisó el usuario.

Los contactos salen ÚNICAMENTE de los documentos de knowledge/. Los textos
copiados de los documentos están marcados "TEXTO DEL DOCUMENTO" y una prueba
verifica que sigan siendo idénticos al original.
"""

from app.brain.schemas import Site, StaffType

# Mensaje oficial de no disponibilidad (copiado tal cual del prompt; NO cambiar).
NOT_AVAILABLE_MESSAGE = (
    "Lo siento, esa información no está disponible en este momento, "
    "ya que mi conocimiento se limita únicamente a los documentos cargados."
)

# APROBADO (2026-11-27): cuando el modelo falla (sin conexión, límite de uso, etc.).
# La palabra "asesor" la reconoce el enrutador y muestra los contactos de
# Gestión Humana según el tipo de personal.
TECHNICAL_ERROR_MESSAGE = (
    "En este momento no puedo responder tu consulta. "
    'Por favor intenta de nuevo en unos minutos o escribe "asesor" '
    "para ver los contactos de Gestión Humana."
)

# APROBADO (texto exacto definido en CLAUDE.md). Lo agrega el formateador al
# final de las respuestas REDACTADAS POR EL MODELO. Nunca en los textos fijos
# (menú, derivación, Mi BP, vacaciones, datos sensibles, preguntas de perfil),
# ni en el mensaje de no disponibilidad ni en el de error técnico.
AI_NOTICE = (
    "Este chatbot de Gestión Humana funciona con inteligencia artificial y puede cometer errores. "
    "Te recomendamos validar la información o resolver cualquier duda con Stefanny Pulgarín, "
    "Analista de Bienestar y RSE, o Michell Román, Asistente Gestión Humana."
)

# APROBADO (2026-11-27). WhatsApp: cuando llega un audio, foto, documento, sticker, etc.
WHATSAPP_TEXT_ONLY = (
    "Por ahora solo puedo leer mensajes de texto. Escríbeme tu pregunta, por favor."
)

# --- WhatsApp: "borrar mis datos" ----------------------------------------------
# La primera frase es la confirmación aprobada del botón web
# "Salir y borrar mis datos". Los tres textos están APROBADOS (2026-11-27).
DELETE_CONFIRMATION = "Se borrará tu conversación. Solo se conservan estadísticas anónimas de uso."

# APROBADO (2026-11-27)
WHATSAPP_DELETE_CONFIRM = (
    f"{DELETE_CONFIRMATION}\n\n"
    "¿Quieres continuar? Responde *SÍ* para borrar o *NO* para cancelar."
)
# APROBADO (2026-11-27)
WHATSAPP_DELETE_DONE = "Listo, tu conversación se borró. Si me vuelves a escribir, empezaremos desde cero."
# APROBADO (2026-11-27). Web y WhatsApp: el historial no responde y no se puede borrar.
DELETE_FAILED = "No pude borrar tus datos en este momento. Intenta de nuevo en unos minutos."
# APROBADO (2026-11-27)
WHATSAPP_DELETE_CANCELLED = "Listo, no borré nada. ¿En qué te puedo ayudar?"

# APROBADO (2026-11-28). Chat web: se superó el límite de mensajes por hora.
WEB_RATE_LIMITED = "Has enviado muchos mensajes seguidos. Espera unos minutos e inténtalo de nuevo."

# Frase del menú inicial que exige el prompt (instrucciones_bot.md).
SCOPE_REMINDER = "Recuerda: este asistente responde únicamente con base en los documentos cargados."

# --- Menú --------------------------------------------------------------------

# Botones de acceso rápido del chat web (cada botón envía este texto).
QUICK_ACTIONS = ["Nómina", "Créditos", "Auxilios", "Mi BP", "Hablar con alguien"]

# APROBADO (2026-11-27)
WHATSAPP_MENU = (
    "¡Hola! Soy Preb-IA, el asistente de Gestión Humana de Prebel. Puedo ayudarte con:\n\n"
    "1. Vinculación y nómina\n"
    "2. Créditos\n"
    "3. Auxilios y beneficios\n"
    "4. Mi Business Partner (BP)\n"
    "5. Hablar con alguien de Gestión Humana\n\n"
    "Escribe el número de una opción o tu pregunta.\n\n"
    f"{SCOPE_REMINDER}\n\n"
    # APROBADO (2026-11-27)
    "Para borrar tu conversación, escribe *borrar mis datos*."
)

# APROBADO (2026-11-27) (en la web las opciones son botones)
WEB_MENU = (
    "¡Hola! Soy Preb-IA, el asistente de Gestión Humana de Prebel. "
    "Puedo ayudarte con vinculación y nómina, créditos, auxilios y beneficios, "
    "tu Business Partner (BP) o los contactos de Gestión Humana.\n\n"
    "Elige una opción o escribe tu pregunta.\n\n"
    f"{SCOPE_REMINDER}"
)

# APROBADO (2026-11-27). Temas tomados de los títulos de los documentos.
PAYROLL_TOPICS = (
    "Sobre vinculación y nómina puedo ayudarte con:\n\n"
    "- Certificados laborales\n"
    "- Retiro de cesantías\n"
    "- Inclusiones en la EPS y en la caja de compensación\n"
    "- Traslados de EPS y a Colpensiones\n"
    "- Días de vacaciones\n"
    "- Incapacidades\n"
    "- Soporte de pago de seguridad social\n"
    "- Actualización de datos\n\n"
    "¿Sobre cuál tienes dudas?"
)

# TEXTO DEL PROMPT (ejemplo 3 de instrucciones_bot.md, pregunta ambigua sobre créditos).
CREDIT_TOPICS = (
    "¿Te refieres a créditos educativos, de salud, para vivienda o calamidad de mascotas? "
    "Puedo darte la información de cualquiera de estos."
)

# APROBADO (2026-11-27). Temas tomados de los títulos de los documentos.
BENEFIT_TOPICS = (
    "Sobre auxilios y beneficios puedo ayudarte con:\n\n"
    "- Auxilios educativos o bonos de desarrollo\n"
    "- Auxilio de incapacidad\n"
    "- Atención de emergencias (EMI) y seguro de vida o invalidez\n"
    "- Auxilio visual u odontológico\n"
    "- Auxilio de alimentación\n"
    "- Programas y auxilio de salud mental\n"
    "- Auxilio para brigadistas o emisores de seguridad\n"
    "- Auxilios de nacimiento, matrimonio, pensión y fallecimiento\n\n"
    "¿Sobre cuál tienes dudas?"
)

# --- Preguntas de perfil -----------------------------------------------------

# APROBADO (2026-11-27). Va solo la primera vez en WhatsApp.
WELCOME = "¡Hola! Soy Preb-IA, el asistente de Gestión Humana de Prebel."

# APROBADO (2026-11-27)
ASK_STAFF_TYPE = (
    "Para darte la información que te corresponde, cuéntame a qué tipo de personal perteneces:\n\n"
    "1. Operativo\n"
    "2. Impulso y mercado\n"
    "3. Administrativo\n"
    "4. Practicante\n\n"
    "Escribe el número o el nombre."
)

# APROBADO (2026-11-27)
ASK_SITE = (
    "¿En qué sede trabajas?\n\n"
    "1. Productora\n"
    "2. Comercial\n"
    "3. Rionegro\n"
    "4. Fuera de sede\n\n"
    "Escribe el número o el nombre."
)

# --- Mi BP -------------------------------------------------------------------

# TEXTO DEL DOCUMENTO (Glosario_Business_Partner_20260922.md). El glosario no
# trae correo ni teléfono de las BP (ver docs/brechas_documentacion.md, punto 9).
BP_BY_SITE = {
    Site.PRODUCTORA: "Nathalia León: quien acompaña a todo el personal de Sede Productora y Sede Rionegro.",
    Site.RIONEGRO: "Nathalia León: quien acompaña a todo el personal de Sede Productora y Sede Rionegro.",
    Site.COMERCIAL: "Laura Jaramillo: quien acompaña a todo el personal de Sede Comercial y quienes se encuentran fuera de sede.",
    Site.FUERA_DE_SEDE: "Laura Jaramillo: quien acompaña a todo el personal de Sede Comercial y quienes se encuentran fuera de sede.",
}


def bp_message(site: Site) -> str:
    """APROBADO (2026-11-27): la frase de apertura; el dato es texto del documento."""
    return f"Tu Business Partner de Gestión Humana es {BP_BY_SITE[site]}"


# --- Vacaciones: saldo de días -----------------------------------------------

# TEXTO DEL DOCUMENTO (Vinculación_y_nomina_20260310.md → 7. Dias de vacaciones).
VACATION_BALANCE_BY_STAFF = {
    StaffType.ADMINISTRATIVO: (
        "Si perteneces a la nómina administrativa, puedes visualizar tus días de vacaciones "
        "ingresando a la Prebelnet, das clic en solicitud de vacaciones y al lado de tu nombre "
        "aparecen los días disponibles."
    ),
    StaffType.OPERATIVO: (
        "Si perteneces a la nómina operativa, el área de nómina cada quincena reporta a los jefes, "
        "coordinadores y líderes el pasivo de vacaciones. La consulta de tus días de vacaciones "
        "la puedes hacer con ellos"
    ),
    StaffType.IMPULSO_Y_MERCADO: (
        "Si perteneces a la nómina impulso y mercado, los días de vacaciones que tienes disponibles "
        "los puedes consultar con linda Salamanca, al correo linda.salamanca@prebel.com.co "
        "o al celular 3102150234"
    ),
}


def vacation_balance_message(staff_type: StaffType | None) -> str:
    """APROBADO (2026-11-27): apertura y cierre; el dato es texto del documento."""
    opening = "Entiendo tu duda. No tengo acceso a tu saldo de días, pero así puedes consultarlo:"
    if staff_type:
        body = VACATION_BALANCE_BY_STAFF[staff_type]
    else:
        body = "\n".join(f"- {text}" for text in VACATION_BALANCE_BY_STAFF.values())
    return f"{opening}\n\n{body}\n\nSi necesitas más detalles, aquí estoy para ayudarte."


# --- Datos sensibles ---------------------------------------------------------

def sensitive_data_message(intranet_url: str) -> str:
    """APROBADO (2026-11-27)."""
    where = f"en la Prebelnet: {intranet_url}" if intranet_url else "en la Prebelnet"
    return (
        "Por tu privacidad, no tengo acceso a información personal como tu salario, "
        f"tus desprendibles de pago o tus datos personales. Puedes consultarla {where}.\n\n"
        'Si tienes dudas, escribe "asesor" para ver los contactos de Gestión Humana.'
    )


# --- Derivación ("hablar con alguien", "asesor") -----------------------------

# Contactos tomados de los documentos (nombre, correo y celular tal como aparecen):
# - Nómina por público: Auxilios → "¿A quién puedo solicitar información...?"
#   y correos de Vinculación → 6. Colpensiones.
# - Certificados e inclusiones EPS: Vinculación → 1 y 3.
# - Bienestar: Créditos y Auxilios (Stefanny Pulgarín).
_PAYROLL_CONTACTS = {
    StaffType.OPERATIVO: [
        "Nómina: Yasmín Yepes · Yasmin.yepes@prebel.com.co",
        "Certificados laborales e inclusiones en la EPS: Angela Quintero · "
        "Angela.quintero@prebel.com.co · Celular 3234830720",
    ],
    StaffType.IMPULSO_Y_MERCADO: [
        "Nómina: Lucía Mejía · lucia.mejias@prebel.com.co · WhatsApp 3104589490",
        "Certificados laborales e inclusiones en la EPS: Michell Román · "
        "michell.roman@prebel.com.co · Celular 3147710112",
    ],
    StaffType.ADMINISTRATIVO: [
        "Nómina: Shirley Silgado · Shirley.silgado@prebel.com.co",
        "Certificados laborales con funciones e inclusiones en la EPS: Michell Román · "
        "michell.roman@prebel.com.co · Celular 3147710112",
    ],
    # Los documentos no dicen quién atiende certificados ni inclusiones EPS de
    # practicantes (ver docs/brechas_documentacion.md): solo el contacto de nómina.
    StaffType.PRACTICANTE: [
        "Nómina: Lucía Mejía · lucia.mejias@prebel.com.co",
    ],
}

_WELLBEING_CONTACT = (
    "Auxilios, beneficios y créditos: Stefanny Pulgarín, Analista de Bienestar y RSE · "
    "stefanny.pulgarin@prebel.com.co · Celular 3104057760"
)

_STAFF_LABELS = {
    StaffType.OPERATIVO: "Personal operativo",
    StaffType.IMPULSO_Y_MERCADO: "Personal impulso y mercado",
    StaffType.ADMINISTRATIVO: "Personal administrativo",
    StaffType.PRACTICANTE: "Personal practicante",
}


def handoff_message(staff_type: StaffType | None, site: Site | None) -> str:
    """APROBADO (2026-11-27). Contactos de Gestión Humana según el tipo de nómina."""
    lines = ["¡Claro! Estos son los contactos de Gestión Humana que te pueden ayudar:", ""]
    if staff_type:
        lines += [f"- {c}" for c in _PAYROLL_CONTACTS[staff_type]]
    else:
        for st, contacts in _PAYROLL_CONTACTS.items():
            lines.append(f"{_STAFF_LABELS[st]}:")
            lines += [f"- {c}" for c in contacts]
            lines.append("")
        lines.append("Para todos:")
    lines.append(f"- {_WELLBEING_CONTACT}")
    if site:
        name = BP_BY_SITE[site].split(":")[0]
        lines.append(f"- Tu Business Partner: {name}")
    lines += ["", "Si necesitas más detalles, aquí estoy para ayudarte."]
    return "\n".join(lines)
