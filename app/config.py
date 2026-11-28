"""Configuración del proyecto, leída desde el archivo .env.

Todas las claves y parámetros viven en .env (nunca en el código).
La plantilla con todas las variables es .env.example.

Uso en cualquier parte del código:
    from app.config import get_settings
    settings = get_settings()
    settings.llm_model
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Carpeta raíz del proyecto (donde están .env, knowledge/, prompts/...).
PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Variables del .env. Los nombres se escriben en MAYÚSCULAS en el .env."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # Ignora variables del .env que aún no se usan.
    )

    # --- General ---
    app_env: str = "development"
    log_level: str = "INFO"

    # --- Modelo de lenguaje (obligatorias) ---
    llm_base_url: str
    # SecretStr evita que la clave aparezca por accidente en logs o errores.
    llm_api_key: SecretStr
    llm_model: str
    llm_temperature: float = 0.1
    llm_max_tokens: int = 2500
    llm_timeout_seconds: float = 60.0
    # Caché de prompt: reutiliza las instrucciones + documentos entre consultas.
    llm_prompt_cache: bool = True

    # --- Historial de conversación ---
    # sqlite (archivo HISTORY_DB_PATH, por defecto) o sqlserver (base ChatbotGH,
    # esquema "historial", con la misma conexión que las métricas: METRICS_DB_*).
    history_backend: Literal["sqlite", "sqlserver"] = "sqlite"
    history_db_path: Path = Path("data/history.db")
    history_max_turns: int = 6  # Mensajes recordados por persona.
    history_retention_days: int = 30  # Días sin escribir tras los cuales se borra el historial.

    # --- Privacidad ---
    # Texto secreto para convertir teléfonos e IDs de sesión en huellas anónimas.
    user_id_salt: SecretStr = SecretStr("")

    # --- Métricas (SQL Server + archivo de respaldo) ---
    metrics_db_server: str = ""  # Vacío = solo archivo de respaldo.
    metrics_db_name: str = "ChatbotGH"
    metrics_db_user: str = ""  # Vacío = autenticación de Windows.
    metrics_db_password: SecretStr = SecretStr("")
    metrics_db_driver: str = "ODBC Driver 17 for SQL Server"
    metrics_fallback_path: Path = Path("data/metrics_fallback.jsonl")

    @property
    def metrics_fallback_file(self) -> Path:
        path = self.metrics_fallback_path
        return path if path.is_absolute() else PROJECT_ROOT / path

    # --- WhatsApp Cloud API (Meta) ---
    whatsapp_access_token: SecretStr = SecretStr("")
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: SecretStr = SecretStr("")  # Palabra que inventas para verificar el webhook.
    whatsapp_app_secret: SecretStr = SecretStr("")  # Para comprobar la firma X-Hub-Signature-256.
    whatsapp_api_version: str = "v23.0"

    # --- WhatsApp por Twilio Sandbox (demo alternativa) ---
    twilio_enabled: bool = False  # False = /webhook/twilio responde 404.
    twilio_account_sid: str = ""
    twilio_auth_token: SecretStr = SecretStr("")  # Para validar X-Twilio-Signature.
    # URL pública EXACTA configurada en Twilio (con ngrok, la de ngrok): Twilio
    # firma con esa URL, no con la que ve el servidor detrás del túnel.
    twilio_webhook_url: str = ""
    # Número del Sandbox de Twilio (formato whatsapp:+1...) y número de prueba
    # para scripts/twilio_trial_check.py (formato whatsapp:+57...).
    twilio_sandbox_number: str = ""
    twilio_test_to: str = ""

    # --- Chat web Preb-IA ---
    web_access_code: SecretStr = SecretStr("")  # Código para entrar al chat web (vacío = sin código).
    # Máximo de mensajes por sesión en una hora (y 4 veces eso por IP). 0 = sin límite.
    web_max_messages_per_hour: int = 30
    whatsapp_public_number: str = ""  # Botón "Por WhatsApp" de la portada.

    # --- Enrutador ---
    # Intranet (Prebelnet) a la que se envía a quien pide datos personales.
    intranet_url: str = ""

    @model_validator(mode="after")
    def _check_history_backend(self) -> "Settings":
        if self.history_backend == "sqlserver" and not self.metrics_db_server:
            raise ValueError(
                "HISTORY_BACKEND=sqlserver necesita METRICS_DB_SERVER (el historial usa la conexión de las métricas)."
            )
        return self

    @property
    def history_db_file(self) -> Path:
        """Ruta completa del historial (las rutas relativas parten de la raíz del proyecto)."""
        path = self.history_db_path
        return path if path.is_absolute() else PROJECT_ROOT / path


@lru_cache
def get_settings() -> Settings:
    """Lee el .env una sola vez y reutiliza el resultado."""
    return Settings()
