# Preb-IA · Chatbot de Gestión Humana de Prebel

Asistente que responde las preguntas de los empleados de **Prebel S.A.S. BIC** sobre trámites de Gestión Humana (vinculación y nómina, créditos, auxilios y beneficios, Business Partner) por **WhatsApp** y por un **chat web**. Responde **solo** con los documentos oficiales de Gestión Humana y, cuando la información no está, lo dice y orienta a la persona adecuada.

> **Estado:** prototipo académico del reto empresarial de **EstudIA** para Prebel. No está aprobado para producción. Ver [Estado y pendientes](#estado-y-pendientes).

---

## Qué hace

- **Dos canales, un solo cerebro:** WhatsApp Cloud API y chat web "Preb-IA" usan la misma lógica. Para demostraciones, WhatsApp también puede ir por **Twilio Sandbox** (`/webhook/twilio`, apagado por defecto).
- **Fiel a los documentos:** el modelo recibe las instrucciones de Gestión Humana y los 4 documentos completos; si algo no está, responde el mensaje oficial de no disponibilidad. Cada respuesta indica su **fuente oficial**.
- **Resuelve sin IA lo que no la necesita:** menú, "hablar con alguien" / "asesor", Mi Business Partner, saldo de vacaciones y datos personales (envía a la intranet). Funciona aunque el modelo esté caído.
- **Según el público:** tipo de personal (operativo, impulso y mercado, administrativo, practicante) y sede.
- **Memoria corta:** recuerda las últimas preguntas para entender seguimientos.
- **Privacidad:** cédulas y celulares se ocultan antes de procesar; teléfonos e IDs de sesión se guardan solo como huella cifrada; borrado a pedido ("Salir y borrar mis datos" en la web, "borrar mis datos" en WhatsApp) y automático tras 30 días sin uso. Política en `/privacidad` (Ley 1581 de 2012).
- **Métricas para Gestión Humana** en SQL Server: categoría, tema, ruta (autoservicio, intranet, escalamiento, no disponible), brechas de documentación, recurrencia, tiempos y costo, con vistas listas para indicadores.
- **Accesible:** WCAG AA, teclado completo, alto contraste, dictado y lectura en voz alta (es-CO).

## Arquitectura

```
WhatsApp ──► /webhook/whatsapp ─┐
                                ├─► Cerebro (app/brain/assistant.py)
Chat web ──► /api/web/chat ─────┘     1. Enmascarar cédulas y teléfonos
                                      2. Perfil e historial (SQLite o SQL Server)
                                      3. Enrutador sin IA (menú, derivación, BP, intranet…)
                                      4. Modelo (OpenRouter · Claude Haiku 5.5) + clasificación JSON
                                      5. Formato por canal + aviso de IA
                                      6. Métrica (SQL Server, con respaldo en archivo)
```

| Pieza | Archivo |
|---|---|
| Configuración (`.env`) | `app/config.py` |
| Cerebro | `app/brain/` (`assistant`, `router`, `llm_client`, `knowledge`, `formatter`, `messages`, `schemas`) |
| Canales | `app/channels/` (`web`, `whatsapp`, `dev` solo en desarrollo) |
| Almacenamiento | `app/storage/` (`history` SQLite, `history_sqlserver` SQL Server, `metrics` SQL Server, `user_id` huella cifrada) |
| Chat web | `app/static/` (HTML, CSS, JS, Roboto, marked y DOMPurify locales; sin CDN) |
| Instrucciones del modelo | `prompts/instrucciones_bot.md` (adaptación obligatoria) y `prompts/formato_salida.md` |
| Conocimiento oficial (**no se modifica**) | `knowledge/` |

## Requisitos

- Windows, Linux o macOS con **Python 3.11+** (probado con 3.13), o **Docker**.
- **SQL Server** con el driver ODBC 17 o 18 (para métricas; sin él, las métricas van a un archivo de respaldo).
- Una clave de **OpenRouter** (u otro proveedor compatible con la API de OpenAI).
- Para WhatsApp: una app de **Meta for Developers** y **ngrok** (o un dominio HTTPS propio).

## Repositorio

Código en GitHub (privado): <https://github.com/JULIAN1982/chatbot-gh-prebel>

```powershell
git clone https://github.com/JULIAN1982/chatbot-gh-prebel.git
```

El `.env` (claves) y la carpeta `data/` (historial y métricas locales) **no** están en el repositorio: cada equipo crea su propio `.env` a partir de `.env.example`.

## Puesta en marcha (local)

```powershell
# 1. Entorno virtual y librerías
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Configuración: copia la plantilla y complétala (nunca subas el .env)
Copy-Item .env.example .env

# 3. Base de métricas (una vez)
sqlcmd -S localhost -E -f 65001 -i scripts\create_metrics_table.sql

# 4. Arrancar
uvicorn app.main:app --reload
```

- Chat web: http://localhost:8000
- Pruebas manuales del cerebro (solo con `APP_ENV=development`): http://localhost:8000/docs → `POST /dev/ask`
- Política de privacidad: http://localhost:8000/privacidad

**Docker:** `docker compose up -d --build` → ver [docs/guia_docker.md](docs/guia_docker.md).
**WhatsApp:** ver [docs/guia_whatsapp.md](docs/guia_whatsapp.md).

## Configuración

Todas las variables están explicadas en [.env.example](.env.example). Las principales:

| Variable | Para qué |
|---|---|
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Proveedor y modelo (cambiar de modelo = editar el `.env`) |
| `LLM_MAX_TOKENS`, `LLM_PROMPT_CACHE` | Largo máximo de respuesta (2500) y caché del prompt |
| `USER_ID_SALT` | Secreto para la huella cifrada de teléfonos y sesiones (no cambiarlo después) |
| `HISTORY_BACKEND` | Dónde se guarda el historial: `sqlite` (archivo, por defecto) o `sqlserver` (esquema `historial` de ChatbotGH) |
| `HISTORY_MAX_TURNS`, `HISTORY_RETENTION_DAYS` | Mensajes recordados (6) y días sin uso antes del borrado automático (30) |
| `METRICS_DB_*`, `METRICS_FALLBACK_PATH` | SQL Server de métricas y archivo de respaldo |
| `WEB_ACCESS_CODE` | Código para entrar al chat web (vacío = sin código) |
| `INTRANET_URL` | Enlace de la Prebelnet para datos personales |
| `WHATSAPP_*` | Credenciales de la app de Meta |
| `TWILIO_*` | WhatsApp por Twilio Sandbox (demo alternativa; `TWILIO_ENABLED=false` lo apaga) |
| `DOCKER_*` | Usuario SQL y modo, solo para Docker |

## Pruebas

```powershell
python -m pytest                 # pruebas automáticas (no llaman al modelo ni a Meta)
python -m scripts.check_demo     # revisión del entorno real antes de una demo
python -m scripts.compare_models --models anthropic/claude-haiku-5.5   # banco de 35 preguntas (gasta crédito)
```

## Scripts

| Script | Para qué |
|---|---|
| `scripts/create_metrics_table.sql` | Base `ChatbotGH`, tabla de métricas y 6 vistas de indicadores |
| `scripts/create_sql_login.sql` | Usuario SQL de la app (Docker): solo insertar métricas |
| `scripts/create_history_tables.sql` | Esquema `historial` (conversaciones, separado de las métricas), permisos de la app y rol `lectura_indicadores` para Gestión Humana |
| `scripts/migrate_history_to_sqlserver.py` | Copia el historial de SQLite a SQL Server (`--solo-revisar` para ver sin escribir) |
| `scripts/resend_metrics.py` | Reenvía a SQL Server las métricas del archivo de respaldo |
| `scripts/check_demo.py` | Revisión rápida: `.env`, documentos, app, SQL Server, WhatsApp, modelo |
| `scripts/ping_llm.py` | Prueba mínima de conexión con el modelo |
| `scripts/compare_models.py` | Compara modelos con el banco de preguntas y genera un informe |
| `scripts/whatsapp_subscribe.py` | Suscribe la app de Meta a la cuenta de WhatsApp Business |
| `scripts/whatsapp_health.py` | Explica en español si el número o la cuenta de WhatsApp están bloqueados |

## Documentación

- [docs/guion_demo.md](docs/guion_demo.md): guion y lista de verificación de la demo.
- [docs/brechas_documentacion.md](docs/brechas_documentacion.md): contradicciones en los documentos de Gestión Humana y propuestas para validar.
- [docs/guia_whatsapp.md](docs/guia_whatsapp.md) y [docs/guia_docker.md](docs/guia_docker.md): configuración paso a paso.
- [CLAUDE.md](CLAUDE.md): decisiones de diseño y estado detallado del proyecto.

## Estado y pendientes

- **WhatsApp:** el webhook recibe y procesa mensajes, pero Meta rechaza la entrega con el error **131031** (cuenta bloqueada por Meta), en trámite.
- **Por validar con Gestión Humana:** las brechas de documentación y las propuestas A (usuario recurrente), B (qué cuenta como autoservicio) y C (qué cuenta como brecha).
- **Para producción:** enlace real de la Prebelnet, línea propia de WhatsApp con token permanente, servidor de Prebel con HTTPS y acceso por la intranet o la red de la empresa (en vez del código de la demo).

## Créditos

Prototipo desarrollado en el reto empresarial de **EstudIA** para **Prebel S.A.S. BIC**. Avatar e interfaz propios (no se usa el logo de Prebel). Tipografía Roboto (SIL OFL 1.1); marked (MIT) y DOMPurify (Apache 2.0 / MPL 2.0), con sus licencias en `app/static/`.
