# Guía: correr Preb-IA con Docker

Docker empaqueta la app con todo lo que necesita (Python, librerías y el driver de SQL Server) en un **contenedor**: una caja aislada que funciona igual en tu PC y en el servidor de Prebel. Con Docker no hace falta instalar Python ni el entorno virtual en el servidor.

```
Tu PC / servidor de Prebel
├── Docker → contenedor "prebia" (puerto 8000)
│              ├── app (chat web, WhatsApp, cerebro)
│              └── /app/data  ◄── carpeta data/ del proyecto (historial y respaldo de métricas)
└── SQL Server (ChatbotGH) ◄── el contenedor entra como host.docker.internal con un usuario SQL
```

## 1. Requisitos (una sola vez)

- **Docker Desktop** instalado y abierto (en el servidor de Prebel: Docker Engine).
- La base **ChatbotGH** creada (paso 8: `scripts/create_metrics_table.sql`).
- SQL Server con **autenticación mixta** y **TCP/IP en el puerto 1433**. En tu PC ya está así.

## 2. Crear el usuario SQL para el contenedor

Desde Docker no sirve la autenticación de Windows. Crea un usuario que **solo puede insertar métricas**:

```powershell
sqlcmd -S localhost -E -f 65001 -i scripts\create_sql_login.sql -v APP_PASSWORD="TuClaveSegura2026"
```

Debe terminar en: `Listo: usuario chatbot_metricas con permiso para insertar métricas en ChatbotGH.`

La clave: mínimo 8 caracteres con mayúsculas, minúsculas y números, **sin comillas ni el signo `$`**.

## 3. Agregar al `.env`

```
DOCKER_METRICS_DB_USER=chatbot_metricas
DOCKER_METRICS_DB_PASSWORD=TuClaveSegura2026
DOCKER_METRICS_DB_SERVER=
DOCKER_APP_ENV=production
```

- `DOCKER_METRICS_DB_SERVER` vacío = el SQL Server del mismo equipo (`host.docker.internal`).
- `DOCKER_APP_ENV=development` si quieres `/docs` → `/dev/ask` dentro de Docker para la demo.
- El resto del `.env` (modelo, WhatsApp, código de acceso…) se usa igual que en local. El `.env` **no** se copia a la imagen.

### Opcional: historial en SQL Server

Por defecto el historial va en `data/history.db` (SQLite). Para guardarlo en SQL Server (esquema `historial` de ChatbotGH, separado de las métricas):

```powershell
sqlcmd -S localhost -E -f 65001 -i scripts\create_history_tables.sql
python -m scripts.migrate_history_to_sqlserver --solo-revisar   # cuánto copiaría
python -m scripts.migrate_history_to_sqlserver                  # copia el historial actual
```

y en el `.env`: `HISTORY_BACKEND=sqlserver`. El contenedor usa el mismo usuario SQL (`chatbot_metricas`), que tiene permisos de leer, escribir y borrar solo en ese esquema. Si SQL Server no responde, el bot sigue contestando sin memoria.

## 4. Arrancar

Detén primero el uvicorn local (los dos usan el puerto 8000).

```powershell
docker compose up -d --build
```

- `--build`: construye la imagen (la primera vez tarda unos minutos).
- `-d`: queda corriendo en segundo plano, aunque cierres la terminal.

Comprobar:

```powershell
docker compose ps
```

Debe decir `prebia … Up … (healthy)` (el "healthy" aparece unos 30 segundos después de arrancar). Luego abre http://localhost:8000 y chatea normalmente.

Ver la terminal de la app (equivale a la ventana de uvicorn):

```powershell
docker compose logs -f
```

(`Ctrl+C` sale de los logs; la app sigue corriendo.)

## 5. Verificar las métricas desde Docker

Haz una pregunta en el chat y luego:

```powershell
sqlcmd -S localhost -E -d ChatbotGH -W -Q "SELECT TOP 3 [timestamp], canal, categoria_consulta, atendido_por FROM dbo.metricas_interacciones ORDER BY id DESC"
```

Debe aparecer la fila nueva. Si en vez de eso crece `data\metrics_fallback.jsonl`, el contenedor no pudo entrar a SQL Server: revisa `docker compose logs` (busca "SQL Server no disponible") y el usuario/clave del paso 3. Cuando lo corrijas, reenvía lo guardado:

```powershell
docker compose exec prebia python -m scripts.resend_metrics
```

## 6. WhatsApp y ngrok con Docker

Igual que en local: el contenedor escucha en el puerto 8000, así que el mismo comando de ngrok funciona:

```powershell
ngrok http 8000 --url=https://TU-DOMINIO.ngrok-free.dev
```

## 7. Comandos del día a día

| Para… | Comando |
|---|---|
| Detener | `docker compose down` |
| Volver a arrancar (sin cambios de código) | `docker compose up -d` |
| Aplicar cambios de código, prompts o documentos | `docker compose up -d --build` |
| Aplicar cambios del `.env` | `docker compose up -d` (recrea el contenedor con las variables nuevas) |
| Ver el estado | `docker compose ps` |
| Ver la terminal de la app | `docker compose logs -f` |

El historial (`data/history.db`) y el respaldo de métricas viven en la carpeta `data/` del proyecto, fuera del contenedor: no se pierden al detenerlo ni al reconstruirlo.

## Problemas frecuentes

| Síntoma | Causa probable |
|---|---|
| `port is already allocated` | El uvicorn local sigue corriendo en el puerto 8000: detenlo. |
| `docker compose ps` dice `unhealthy` | Mira `docker compose logs`: casi siempre falta una variable obligatoria del `.env` (por ejemplo `LLM_API_KEY`). |
| Las métricas van al archivo de respaldo | Usuario o clave SQL incorrectos, o el usuario no existe (paso 2). |
| `Login failed for user 'chatbot_metricas'` | La clave del `.env` no coincide con la del paso 2: vuelve a ejecutar el paso 2 con la misma clave. |
| No conecta a SQL Server (tiempo agotado) | SQL Server sin TCP/IP o el firewall de Windows bloquea el puerto 1433. |

## En el servidor de Prebel (si se aprueba)

1. Instalar Docker Engine y copiar el proyecto (sin `.env` ni `data/`).
2. Crear el `.env` del servidor a partir de `.env.example` (con un `USER_ID_SALT` nuevo y largo).
3. Crear la base y el usuario SQL (pasos 8 de CLAUDE.md y 2 de esta guía). Si SQL Server está en otra máquina, poner su nombre en `DOCKER_METRICS_DB_SERVER`.
4. `docker compose up -d --build`.
5. Publicar el puerto 8000 detrás del proxy HTTPS de Prebel (en vez de ngrok) y apuntar el webhook de WhatsApp a ese dominio.
