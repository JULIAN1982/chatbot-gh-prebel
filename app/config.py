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

from pydantic import SecretStr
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

    # --- Historial de conversación (SQLite) ---
    history_db_path: Path = Path("data/history.db")
    history_max_turns: int = 6  # Mensajes recordados por persona.

    # --- Privacidad ---
    # Texto secreto para convertir teléfonos e IDs de sesión en huellas anónimas.
    user_id_salt: SecretStr = SecretStr("")

    # --- Enrutador ---
    # Intranet (Prebelnet) a la que se envía a quien pide datos personales.
    intranet_url: str = ""

    @property
    def history_db_file(self) -> Path:
        """Ruta completa del historial (las rutas relativas parten de la raíz del proyecto)."""
        path = self.history_db_path
        return path if path.is_absolute() else PROJECT_ROOT / path


@lru_cache
def get_settings() -> Settings:
    """Lee el .env una sola vez y reutiliza el resultado."""
    return Settings()
