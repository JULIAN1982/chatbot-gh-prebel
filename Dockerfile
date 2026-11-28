# Preb-IA · imagen Docker para el despliegue on-premise.
#
# Un "contenedor" es una caja aislada con todo lo que la app necesita
# (Python, librerías, driver de SQL Server), igual en cualquier servidor.
#
# Construir y arrancar:  docker compose up -d --build
# Guía paso a paso:      docs/guia_docker.md
#
# El .env NO se copia a la imagen: Docker Compose pasa las variables al
# arrancar (ver docker-compose.yml). Así la imagen no contiene secretos.

# Debian 12 (bookworm): es la versión para la que Microsoft publica el driver ODBC.
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Driver ODBC 18 de Microsoft para SQL Server (métricas).
# libgssapi-krb5-2: el driver la necesita para cargar (si falta: "Can't open lib … file not found").
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl gnupg ca-certificates unixodbc libgssapi-krb5-2 \
 && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc \
    | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
 && echo "deb [arch=amd64,arm64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" \
    > /etc/apt/sources.list.d/mssql-release.list \
 && apt-get update \
 && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 \
 && apt-get purge -y curl gnupg \
 && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Usuario sin privilegios: la app no corre como administrador del contenedor.
RUN useradd --create-home --uid 1000 prebia

# Primero las librerías (Docker reutiliza esta capa si requirements.txt no cambia).
COPY requirements.txt .
RUN pip install -r requirements.txt

# Código, instrucciones y documentos de conocimiento.
COPY app ./app
COPY prompts ./prompts
COPY knowledge ./knowledge
COPY scripts ./scripts

# data/ guarda el historial (SQLite) y el respaldo de métricas; se monta
# como volumen para que no se pierda al actualizar el contenedor.
RUN mkdir -p /app/data && chown -R prebia:prebia /app/data
USER prebia

EXPOSE 8000

# Docker revisa cada 30 s que la app responda en /health.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# --proxy-headers: respeta la dirección real del visitante cuando hay ngrok
# o un proxy delante. Un solo proceso: el historial SQLite y el freno de
# intentos del código de acceso viven en memoria de este proceso.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
