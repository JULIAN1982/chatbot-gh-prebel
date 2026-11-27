"""Identificador anónimo del usuario.

El teléfono (WhatsApp) o el ID de sesión (web) nunca se guardan tal cual:
se convierten en un "hash", una huella de 64 caracteres que no se puede
revertir. La misma persona siempre da la misma huella, así se reconoce
cuando vuelve, sin guardar su número.

La sal (USER_ID_SALT del .env) es un texto secreto que se mezcla con el
número antes de calcular la huella, para que nadie pueda adivinarla
probando números de teléfono.
"""

import hashlib
import hmac


def hash_user_id(raw_id: str, salt: str) -> str:
    """Devuelve la huella anónima de un teléfono o ID de sesión."""
    if not raw_id or not raw_id.strip():
        raise ValueError("El identificador del usuario está vacío.")
    if not salt:
        raise ValueError("Falta USER_ID_SALT en el .env.")
    normalized = raw_id.strip()
    return hmac.new(salt.encode("utf-8"), normalized.encode("utf-8"), hashlib.sha256).hexdigest()
