"""Tipos de datos compartidos del cerebro: canales, tipo de personal, sede
y la clasificación de cada consulta (que luego va a las métricas).

Los valores (en minúsculas) son exactamente los definidos por Gestión Humana.
"""

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator


class Channel(StrEnum):
    WHATSAPP = "whatsapp"  # WhatsApp Cloud API de Meta
    WEB = "web"
    WHATSAPP_TWILIO = "whatsapp_twilio"  # WhatsApp por Twilio Sandbox (demo alternativa)

    @property
    def is_whatsapp(self) -> bool:
        """Meta y Twilio son WhatsApp: mismo formato, menú numerado y comandos.
        Solo se distinguen en las métricas (campo canal)."""
        return self in (Channel.WHATSAPP, Channel.WHATSAPP_TWILIO)

    @property
    def prompt_value(self) -> str:
        """Canal que se le indica al modelo (formato_salida.md solo conoce whatsapp y web)."""
        return Channel.WHATSAPP.value if self.is_whatsapp else self.value


class StaffType(StrEnum):
    OPERATIVO = "operativo"
    IMPULSO_Y_MERCADO = "impulso_y_mercado"
    ADMINISTRATIVO = "administrativo"
    PRACTICANTE = "practicante"  # Nombrado en Auxilios ("Personal Practicante") e incapacidades ("PP").


class Site(StrEnum):
    PRODUCTORA = "productora"
    COMERCIAL = "comercial"
    RIONEGRO = "rionegro"
    FUERA_DE_SEDE = "fuera_de_sede"


class Category(StrEnum):
    VINCULACION_Y_NOMINA = "vinculacion_y_nomina"
    CREDITOS_Y_CONDICIONES = "creditos_y_condiciones"
    AUXILIOS_Y_BENEFICIOS = "auxilios_y_beneficios"
    GLOSARIO_BP = "glosario_bp"
    INTRANET_DATOS_SENSIBLES = "intranet_datos_sensibles"
    ESCALAMIENTO_GH = "escalamiento_gh"
    FUERA_DE_ALCANCE = "fuera_de_alcance"
    MENU_SALUDO = "menu_saludo"  # Solo lo asigna el enrutador (código).


class Route(StrEnum):
    AUTOSERVICIO_KB = "autoservicio_kb"
    REDIRIGIDO_INTRANET = "redirigido_intranet"
    ESCALADO_GH = "escalado_gh"
    NO_DISPONIBLE = "no_disponible"
    MENU = "menu"  # Solo lo asigna el enrutador (código).


class Classification(BaseModel):
    """Clasificación de una consulta. La devuelve el modelo en un bloque
    JSON aparte de la respuesta, o la pone el código (enrutador / errores)."""

    categoria_consulta: Category
    tema_especifico: str = Field(default="", max_length=120)
    ruta_tomada: Route
    requirio_escalamiento: bool = False
    motivo_o_brecha: str = Field(default="", max_length=500)
    fuente: str = Field(default="", max_length=500)

    @field_validator("tema_especifico", "motivo_o_brecha", "fuente", mode="before")
    @classmethod
    def _clean_text(cls, value: object) -> str:
        """Acepta null y recorta espacios y textos demasiado largos."""
        if value is None:
            return ""
        text = str(value).strip()
        return text[:500]
