"""Revisiones de los archivos de Docker (no construyen la imagen)."""

import re
from pathlib import Path

from app.storage.metrics import COLUMNS

ROOT = Path(__file__).parent.parent


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_env_file_never_goes_into_the_image():
    ignore = read(".dockerignore").splitlines()
    assert ".env" in ignore and "data/" in ignore and ".venv/" in ignore
    dockerfile = read("Dockerfile")
    assert not re.search(r"COPY\s+\.\s", dockerfile)  # No se copia "todo".
    assert ".env" not in re.findall(r"COPY\s+(\S+)", dockerfile)


def test_dockerfile_basics():
    dockerfile = read("Dockerfile")
    assert "msodbcsql18" in dockerfile and "libgssapi-krb5-2" in dockerfile
    assert "USER prebia" in dockerfile  # No corre como root.
    assert "HEALTHCHECK" in dockerfile and "/health" in dockerfile
    for folder in ("app", "prompts", "knowledge", "scripts"):
        assert f"COPY {folder} ./{folder}" in dockerfile


def test_compose_uses_sql_user_and_data_volume():
    compose = read("docker-compose.yml")
    assert "env_file: .env" in compose
    assert "host.docker.internal" in compose and "ODBC Driver 18 for SQL Server" in compose
    assert "${DOCKER_METRICS_DB_USER" in compose and "${DOCKER_METRICS_DB_PASSWORD" in compose
    assert "./data:/app/data" in compose
    env_example = read(".env.example")
    for var in ("DOCKER_METRICS_DB_USER", "DOCKER_METRICS_DB_PASSWORD", "DOCKER_METRICS_DB_SERVER", "DOCKER_APP_ENV"):
        assert re.search(rf"(?m)^{var}=", env_example), var
    assert re.search(r"(?m)^DOCKER_METRICS_DB_PASSWORD=$", env_example)  # Sin clave real en la plantilla.


def test_sql_login_only_inserts_metrics():
    script = read("scripts/create_sql_login.sql")
    assert "GRANT INSERT ON dbo.metricas_interacciones TO chatbot_metricas" in script
    assert "$(APP_PASSWORD)" in script  # La clave se pasa al ejecutar, no está en el archivo.
    assert not re.search(r"GRANT\s+(SELECT|UPDATE|DELETE|ALTER|CONTROL)", script)
    assert "metricas_interacciones" in read("app/storage/metrics.py") and COLUMNS
