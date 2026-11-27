"""Textos fijos que el bot envía sin pasar por el modelo.

Cualquier texto nuevo aquí debe aprobarlo el usuario antes de usarse
en la demo. Los textos marcados como BORRADOR aún no están aprobados.
"""

# Mensaje oficial de no disponibilidad (copiado tal cual del prompt; NO cambiar).
NOT_AVAILABLE_MESSAGE = (
    "Lo siento, esa información no está disponible en este momento, "
    "ya que mi conocimiento se limita únicamente a los documentos cargados."
)

# APROBADO (2026-11-27): cuando el modelo falla (sin conexión, límite de uso, etc.).
# La palabra "asesor" la debe reconocer el enrutador (paso 6) y mostrar los
# contactos de Gestión Humana según el tipo de personal.
TECHNICAL_ERROR_MESSAGE = (
    "En este momento no puedo responder tu consulta. "
    'Por favor intenta de nuevo en unos minutos o escribe "asesor" '
    "para ver los contactos de Gestión Humana."
)
