# CLAUDE.md — Chatbot de Gestión Humana · Prebel S.A.S. BIC

## Contexto del proyecto

- **Cliente:** Prebel S.A.S. BIC, fabricante colombiano de cosméticos.
- **Origen:** reto empresarial de EstudIA.
- **Problema:** los empleados (operativos y administrativos) no saben cómo canalizar sus preguntas sobre trámites de Gestión Humana. Hoy existe un GPT público en ChatGPT; el objetivo es llevar ese asistente a **WhatsApp** y a un **chat web**.
- **Usuarios:** todos los empleados de Prebel, con consultas diarias.
- **Sensibilidad de datos:** la información es interna pero **no sensible**.

## Estado del proyecto

- Es un **prototipo para presentar a Prebel**. **Aún no está aprobado para producción.**
- La **demo corre en el computador del usuario** (Windows, Python 3.13), expuesta a internet con **ngrok** (dominio fijo gratuito recomendado).
- Si Prebel lo aprueba, el despliegue final será en su **servidor local (on-premise)** con Docker. Diseñar pensando en ese paso, sin sobredimensionar el prototipo.
- **Arquitectura aprobada por el usuario el 2026-11-27** (ver abajo). Avance en "Orden de construcción".

## Estado al 27/11/2026

### Qué funciona (probado en vivo por el usuario)

- **Chat web Preb-IA completo**, en local, en Docker y por ngrok (`https://chivalry-voice-both.ngrok-free.dev`):
  - portada, código de acceso (opcional) y paso inicial;
  - conversación con accesos rápidos, etiqueta de categoría y "Fuente oficial";
  - dictado y lectura en voz alta, alto contraste y teclado;
  - "Salir y borrar mis datos".
- **Cerebro:**
  - modelo Claude Haiku 5.5 vía OpenRouter, con caché de prompt;
  - enrutador sin IA (menú, derivación, Mi BP, saldo de vacaciones, datos sensibles) y enmascarado de cédulas y teléfonos;
  - formato por canal y aviso de IA solo en las respuestas del modelo.
- **Datos:**
  - métricas en SQL Server (`ChatbotGH`, 6 vistas) con archivo de respaldo;
  - **historial en SQL Server** (`HISTORY_BACKEND=sqlserver`, esquema `historial`, ya copiado desde SQLite) con borrado a los 30 días sin uso;
  - rol `lectura_indicadores` para Gestión Humana: ve los indicadores, no las conversaciones.
- **Privacidad:** `/privacidad` (Ley 1581) con los datos reales del responsable, comando de WhatsApp "borrar mis datos" y botón web.
- **Docker:** el contenedor queda `healthy` y guarda métricas e historial en SQL Server con el usuario `chatbot_metricas`.
- **Pruebas:** 272 automáticas (más 7 contra SQL Server con `PREBIA_TEST_SQLSERVER=1`) y banco de 35 preguntas.
- **WhatsApp, parcial:** webhook verificado, app publicada en Meta y la cuenta de WhatsApp Business suscrita a la app. Los mensajes del celular **llegan** y el bot **responde**, pero Meta no los entrega (ver Pendiente 1).

### Pendiente

1. **Bloqueo de WhatsApp en Meta.** Meta acepta el envío y luego falla con **131031 "Business Account locked"**; `check_demo` muestra `BLOCKED`. **Mientras tanto, la demo de WhatsApp puede ir por Twilio Sandbox** (`docs/guia_whatsapp.md`).
   - Para ver qué entidad está bloqueada y por qué: `python -m scripts.whatsapp_health 978582708266959`.
   - Se resuelve en *Business Support Home* de Meta, pidiendo revisión.
   - Alternativa si no se levanta a tiempo: nueva app con otra cuenta de WhatsApp Business de prueba; luego repetir `docs/guia_whatsapp.md` y `scripts/whatsapp_subscribe.py`.
   - Cuando funcione: probar la guía en el celular (incluido "borrar mis datos") y marcar el paso 10 ✅.
2. **Ensayo de la demo con cronómetro**, siguiendo `docs/guion_demo.md`, y anotar en su tabla F.
3. **Video de respaldo**: la web y, si Meta desbloquea, WhatsApp.
4. **Presentación para Prebel.** Puede salir de las secciones C, D y G de `docs/guion_demo.md`, la comparación de modelos de este archivo y `docs/brechas_documentacion.md`.
5. **Opcionales:**
   - probar en vivo "SQL Server no responde" (punto 8 de las pruebas del historial);
   - borrar `data/history.db` cuando el historial en SQL Server lleve unos días sin problemas;
   - `INTRANET_URL` sigue con el valor de ejemplo;
   - Gestión Humana debe validar las propuestas A, B y C y las brechas.

### Cómo arrancar todo mañana

1. Abre **Docker Desktop**. Revisa que SQL Server esté encendido: `Get-Service MSSQLSERVER` debe decir `Running`.
2. Si vas a usar WhatsApp: genera un **token nuevo** en Meta (dura 24 horas) y cámbialo en `WHATSAPP_ACCESS_TOKEN` del `.env`.
3. En la carpeta del proyecto (PowerShell):
   ```powershell
   .venv\Scripts\Activate.ps1
   docker compose up -d          # agrega --build si cambió el código
   docker compose ps             # debe decir (healthy)
   ```
   (Alternativa sin Docker: `docker compose down` y luego `uvicorn app.main:app --reload`.)
4. En otra terminal: `ngrok http 8000 --url=https://chivalry-voice-both.ngrok-free.dev`
5. Revisión general: `python -m scripts.check_demo --url https://chivalry-voice-both.ngrok-free.dev`. Todo debe salir ✅, salvo WhatsApp mientras siga el bloqueo y el aviso de `INTRANET_URL`.
6. ¿Sigue el bloqueo de Meta?: `python -m scripts.whatsapp_health 978582708266959`
7. Abre http://localhost:8000 (o la URL de ngrok) y, para pruebas, `/docs` (con `DOCKER_APP_ENV=development`).
8. Para ver la terminal de la app: `docker compose logs -f`. Para apagar: `docker compose down`.

## Recursos que aporta Prebel

- Una **línea celular** para WhatsApp (se usará después; la demo usa el **número de prueba de Meta**).
- Un **servidor local (on-premise)** para el despliegue final, si se aprueba.

## Base de conocimiento y system prompt

- Única fuente de verdad: los **4 documentos de conocimiento** en [knowledge/](knowledge/):
  1. `Auxilios_y_beneficios_Prebel_20260310.md`
  2. `Creditos_Prebel_20260310.md`
  3. `Vinculación_y_nomina_20260310.md`
  4. `Glosario_Business_Partner_20260922.md`
- [knowledge/Instrucciones_Tono_Ejemplos_Restricciones.md](knowledge/Instrucciones_Tono_Ejemplos_Restricciones.md) es el original de reglas. **Todo `knowledge/` es material oficial de Prebel: NUNCA modificarlo.** El original de instrucciones no se carga como conocimiento.
- **El system prompt es [prompts/instrucciones_bot.md](prompts/instrucciones_bot.md)**, versión adaptada y **OBLIGATORIA**. Cambios respecto al original:
  - Nombra los 4 documentos, dice "cuatro archivos" en la prohibición y "Sin alterar significado" aplica a los 4.
  - Dice "Este asistente" en vez de "Este asistente GPT".
  - **El aviso final de IA lo agrega el código, no el modelo.** El prompt le indica al modelo que no lo escriba.
  - Agrega la sección "Formato por canal".
  - Regla nueva "Datos de contextos distintos": si dos documentos dan datos distintos para contextos distintos, cada dato se presenta con su contexto, sin mezclarlos. Si es una contradicción real, se da el dato del documento principal del tema, se sugiere confirmar con Gestión Humana y se registra en `motivo_o_brecha`. Caso real: incapacidad, con 5 días hábiles como regla general de entrega y 3 días hábiles como requisito del auxilio.
  - "Referencia interna": la fuente va en el campo `fuente` del bloque de clasificación, no en el texto (alimenta el panel "Fuente oficial"). El ejemplo 1 conserva su línea "Fuente:" porque los ejemplos no se tocan; el código la quita si el modelo la copia.
  - El mensaje de no disponibilidad, los ejemplos y las restricciones se conservan intactos.
- Las instrucciones técnicas de formato de salida (el JSON de clasificación) irán en un archivo aparte, `prompts/formato_salida.md`, que el código añade después de `instrucciones_bot.md`. Así el prompt principal sigue siendo legible para Gestión Humana.
- Las contradicciones encontradas en los documentos están en [docs/brechas_documentacion.md](docs/brechas_documentacion.md), para presentarlas a Prebel.

### Regla de oro

Si la respuesta **no está en los `.md`**, el bot **NO inventa, NO deduce y NO busca en internet**. Responde exactamente:

> "Lo siento, esa información no está disponible en este momento, ya que mi conocimiento se limita únicamente a los documentos cargados."

### Aviso final (lo agrega el código)

Va **solo** al final de las respuestas **redactadas por el modelo** (decisión del usuario, 2026-11-27). Nunca en los textos fijos del enrutador (menú, preguntas de perfil, derivación, Mi BP, vacaciones, datos sensibles), ni en el mensaje de no disponibilidad, ni en el de error técnico. Texto exacto:

> "Este chatbot de Gestión Humana funciona con inteligencia artificial y puede cometer errores. Te recomendamos validar la información o resolver cualquier duda con Stefanny Pulgarín, Analista de Bienestar y RSE, o Michell Román, Asistente Gestión Humana."

## Arquitectura aprobada

### Dos canales, un solo cerebro

- **WhatsApp Cloud API** (webhook) y **chat web "Preb-IA"**. Ambos llaman al **mismo cerebro**. Cada canal solo recibe el mensaje y da formato a la respuesta. No duplicar lógica entre canales.
- Flujo del cerebro: **enrutador → historial (SQLite) → modelo → formateador por canal → aviso final → métricas**.
- WhatsApp: verificar la firma `X-Hub-Signature-256`, responder 200 de inmediato, procesar en segundo plano, descartar mensajes duplicados por su ID y respetar el límite de 4096 caracteres.
- **Implementación (paso 10):** `app/channels/whatsapp.py`.
  - `GET /webhook/whatsapp`: verificación de Meta con `WHATSAPP_VERIFY_TOKEN`.
  - `POST /webhook/whatsapp`:
    - Comprueba la firma HMAC con `WHATSAPP_APP_SECRET` y responde 200; el mensaje se atiende con `BackgroundTasks`.
    - Los duplicados se descartan con la tabla SQLite `processed_messages` (IDs de los últimos 3 días).
  - Al recibir un mensaje: lo marca como leído con el indicador "escribiendo…" y lo pasa al cerebro con `user_id` = número.
  - La respuesta (`full_text`, con aviso si aplica) se parte con `split_for_whatsapp`.
  - Audios, imágenes y similares reciben `WHATSAPP_TEXT_ONLY`.
  - Si algo falla, se envía `TECHNICAL_ERROR_MESSAGE`.
  - Los logs muestran el número enmascarado (`5730…4567`).
  - El envío usa `urllib` (sin librerías extra).
  - Guía de configuración: `docs/guia_whatsapp.md`.
  - **Diagnóstico:**
    - El webhook registra los avisos de estado (sent, delivered, read, failed). Los fallidos muestran código, título, mensaje y detalle de Meta, con el número enmascarado.
    - También revisa la respuesta de Meta al enviar: estado inicial, `errors` y `warnings`, y si el `wa_id` registrado difiere del número enviado.
  - **Scripts de soporte** (usan el token del `.env` sin mostrarlo):
    - `scripts/whatsapp_subscribe.py <WABA_ID> [--solo-revisar]`: suscribe la app a la cuenta de WhatsApp Business. Fue necesario: sin eso no llegaban los mensajes reales.
    - `scripts/whatsapp_health.py <WABA_ID> [--numero ID]`: lee `health_status` del número y de la cuenta y dice en español qué está bloqueado y por qué.
  - IDs de la demo: WABA `978582708266959`, Phone Number ID `1480367571818705` (no son secretos).
- **Canal alternativo: Twilio WhatsApp Sandbox** (28/11/2026, porque Meta bloquea con 131031; el canal de Meta no se tocó).
  - `app/channels/twilio_whatsapp.py`, `POST /webhook/twilio`:
    - recibe el formulario de Twilio (`From`, `Body`, `MessageSid`, `NumMedia`) y lo lee a mano, sin python-multipart;
    - valida `X-Twilio-Signature` con `twilio.request_validator.RequestValidator` (librería `twilio==9.13.0`) y **`TWILIO_WEBHOOK_URL`**, la URL pública de ngrok, porque Twilio firma con esa;
    - si la firma no es válida responde 403; con `TWILIO_ENABLED=false` responde 404, y sin token o URL, 503.
  - Usa el mismo cerebro con `Channel.WHATSAPP_TWILIO`:
    - `Channel.is_whatsapp` hace que formato, menú numerado, pregunta del tipo de personal y "borrar mis datos" sean iguales a Meta;
    - `prompt_value` le dice "whatsapp" al modelo;
    - en las métricas, `canal = whatsapp_twilio`.
  - `From` "whatsapp:+57…" → se quitan "whatsapp:" y "+", así la huella es igual a la del canal de Meta.
  - Duplicados por `MessageSid` con `claim_message`. Si `NumMedia > 0` (o el cuerpo está vacío), responde `WHATSAPP_TEXT_ONLY`.
  - Responde con TwiML (`MessagingResponse`) en la misma petición; Twilio espera como máximo 15 s. Los mensajes van partidos en partes de hasta 1600 caracteres con `split_for_whatsapp`.
  - **SQL Server:** `CK_metricas_canal` ahora acepta `whatsapp_twilio`. `create_metrics_table.sql` reemplaza la restricción en bases ya creadas (hay que **volver a ejecutarlo**), y `vw_consultas_por_dia_categoria` suma Meta y Twilio en la columna `whatsapp`.
  - La política de privacidad nombra a Twilio como intermediario en las demostraciones.
  - Guía: `docs/guia_whatsapp.md`, sección "Demo con Twilio Sandbox" (cuenta, sandbox, `join`, que dura 3 días, URL de ngrok). Pruebas: `tests/test_twilio_whatsapp.py`.
  - **Publicar la app en Meta** exige una política de privacidad y un ícono:
    - La política es `app/static/privacidad.html` y se sirve en `/privacidad`. Está en lenguaje simple y cita la Ley 1581 de 2012 y el Decreto 1377 de 2013. Explica los datos que se procesan, sus finalidades, el proveedor de IA (OpenRouter/Claude), Meta, la retención del historial y los derechos ante la SIC.
    - Tiene marcadores `[NOMBRE DEL RESPONSABLE]`, `[CORREO DE CONTACTO]` y `[CIUDAD]` que el usuario debe reemplazar; nunca se inventan contactos.
    - **Si cambia lo que se guarda o cuánto tiempo, la política debe actualizarse.** Una prueba compara el número de mensajes del historial.
    - El ícono es `docs/preb-ia-icono-1024.png` (1024×1024), generado a partir de `avatar.svg`.
  - **Privacidad (decisión del usuario, 2026-11-27):**
    - **Borrado automático:** quien pasa `HISTORY_RETENTION_DAYS=30` días sin escribir pierde la conversación y el perfil (`HistoryStore.purge_inactive`, que se revisa al arrancar y como máximo una vez por hora). Al volver, empieza de cero y no cuenta como recurrente. Las métricas anónimas no se tocan.
    - **Comando de WhatsApp "borrar mis datos"** (y variantes como "eliminar mis datos" o "borrar mi conversación"):
      - Pide confirmación con el texto aprobado del botón web más "Responde *SÍ* para borrar o *NO* para cancelar" (`Pending.DELETE_CONFIRM`).
      - SÍ → borra y responde `WHATSAPP_DELETE_DONE`. NO → `WHATSAPP_DELETE_CANCELLED`. Cualquier otro mensaje cancela y se responde normalmente.
      - Se atiende antes de la pregunta del tipo de personal. Sin aviso de IA. Métrica `menu_saludo` / `menu` con el tema "borrar mis datos: …".
    - La política (`/privacidad`, sección 6 `#borrado`) explica ambas cosas; hay pruebas que comparan los 30 días y los 6 mensajes con la configuración.
    - `WHATSAPP_TEXT_ONLY`, `WHATSAPP_DELETE_CONFIRM`, `WHATSAPP_DELETE_DONE` y `WHATSAPP_DELETE_CANCELLED` están APROBADOS. La confirmación acepta sí o no sin importar mayúsculas ni tilde ("si", "SI", "Sí", "no", "NO"…).
    - El menú de WhatsApp termina con "Para borrar tu conversación, escribe *borrar mis datos*." (APROBADO). El menú web no lo lleva, porque tiene un botón para eso.

### Piezas del cerebro (`app/brain/`)

| Pieza | Responsabilidad |
|---|---|
| `knowledge.py` | Carga `instrucciones_bot.md` + `formato_salida.md` + los 4 documentos completos en cada consulta (unas 12.000 palabras, caben; no se usa base vectorial). |
| `llm_client.py` | **Único** punto de llamada al modelo. API compatible con OpenAI. Proveedor y modelo se cambian solo con el `.env`. |
| `router.py` | Resuelve sin modelo: menú, derivación ("hablar con alguien", "asesor"), datos sensibles (salario propio, desprendible, datos personales → `INTRANET_URL`) y enmascarado de cédulas y teléfonos. **No debe interceptar "¿dónde consulto mis días de vacaciones?"**: los documentos sí explican dónde consultarlos según el tipo de personal (caso `vacaciones_impulso` del banco). El "saldo de vacaciones" **ya no es dato sensible** (decisión del usuario): solo si piden el saldo exacto ("¿cuántos días me quedan?"), el enrutador responde dónde consultarlo con el texto del documento según el tipo de personal (sección 7). Otras reglas: el saludo solo va al menú si no trae pregunta; la derivación solo en mensajes de hasta 10 palabras; "actualizar mis datos" va al modelo (está en los documentos); el dinero ($, pesos) y las fechas no se enmascaran. En WhatsApp se pregunta el tipo de personal una sola vez y luego se responde el mensaje original; la sede se pregunta en "Mi BP" si falta. El menú y las preguntas de perfil no llevan aviso de IA ni se guardan en el historial. |
| `formatter.py` | Formato por canal + aviso final. WhatsApp: tablas (Markdown y HTML) → listas, `**`/`__`/títulos → `*negrita*`, viñetas `*`/`•` → `-`, enlaces → "texto: url", quita `<u>`/`<br>`. Web: conserva el Markdown y solo quita `<u>`/`<br>`. El aviso va en un campo aparte (`notice`): WhatsApp lo pega al final y la web lo mostrará con estilo propio. **Aviso solo en respuestas redactadas por el modelo** (ver "Aviso final"). `split_for_whatsapp` parte los mensajes de más de 4096 caracteres (lo usará el canal en el paso 10). El historial guarda el texto sin formato. |
| `messages.py` | Textos fijos (menú, derivación, intranet). Se presentan al usuario para aprobación antes de usarlos. Todos los actuales están **APROBADOS (2026-11-27)**. Los textos copiados de los documentos (BP, vacaciones) se dejan idénticos al original, con sus errores incluidos (brecha 10), y una prueba verifica que no cambien. |
| `assistant.py` | Orquesta el flujo. |

### Formato de respuesta por canal

| Canal    | Tablas | Negrita                  | Menú                          |
|----------|--------|--------------------------|-------------------------------|
| WhatsApp | **No** (el código convierte las tablas en listas como red de seguridad) | `*texto*` (un asterisco) | Texto con números |
| Web      | Sí     | Markdown normal          | Botones de acceso rápido      |

### Tipo de personal y sede

- Tipo de personal: `operativo`, `impulso_y_mercado`, `administrativo`, `practicante` (agregado el 2026-11-27: los documentos lo nombran en Auxilios y en incapacidades "PP"). Para practicantes, los documentos solo dan el contacto de nómina (Lucía Mejía); certificados, inclusiones EPS y vacaciones no están documentados (brecha 8), así que la derivación muestra solo nómina y el saldo de vacaciones va al modelo.
- Sede: `productora`, `comercial`, `rionegro`, `fuera_de_sede` (las del Glosario).
- **Web:** el paso inicial pide **tipo de personal y sede**.
- **WhatsApp:** el bot pregunta el tipo de personal la primera vez. La sede la pregunta **solo cuando hace falta** (por ejemplo, "Mi BP"). Ambos datos se guardan en SQLite.
- Los dos se pasan al modelo, para responder según el público, y se guardan en las métricas.
- **Derivación:** contacto según el tipo de nómina, usando **solo** los contactos que aparecen en los documentos.

### Memoria (SQLite)

- **Dónde (`HISTORY_BACKEND`, decisión del usuario 2026-11-27):** `sqlite` por defecto (`data/history.db`) o `sqlserver`, que usa la base ChatbotGH, el **esquema `historial`** (tablas `usuarios`, `mensajes`, `mensajes_procesados`) y la misma conexión que las métricas (`METRICS_DB_*`). Si `sqlserver` no tiene `METRICS_DB_SERVER`, la configuración falla al arrancar.
  - `app/storage/history_sqlserver.py`: `SqlServerHistoryStore` hace lo mismo que la versión SQLite (contrato `HistoryBackend`). Las fechas se guardan en `DATETIME2` con hora de Colombia, porque pyodbc no lee `DATETIMEOFFSET`.
  - `ResilientHistory`: si SQL Server falla, el bot responde **sin memoria**. Registra "Historial no disponible…" en la terminal, deja `es_recurrente` vacío, no pregunta el tipo de personal, detecta los duplicados de WhatsApp en memoria y no reintenta durante 60 s. **Borrar con la base caída lanza `HistoryUnavailable`, nunca se finge el borrado:**
    - web: 503 con `DELETE_FAILED`, y la página no borra nada local;
    - WhatsApp: responde `DELETE_FAILED` ("No pude borrar tus datos en este momento. Intenta de nuevo en unos minutos.", APROBADO).
  - `scripts/create_history_tables.sql`:
    - crea el esquema y las tablas;
    - da a `chatbot_metricas` SELECT, INSERT, UPDATE y DELETE **solo en `historial`**; en las métricas sigue solo con INSERT;
    - crea el rol `lectura_indicadores` para Gestión Humana, con SELECT solo en las 6 vistas `dbo.vw_*` y **DENY** en `historial`. El DENY no aplica a administradores.
  - `scripts/migrate_history_to_sqlserver.py [--solo-revisar] [--origen ruta]`: copia SQLite → SQL Server todo o nada. Salta a las personas que ya están y no borra `history.db`.
  - Pruebas: los mismos casos corren sobre SQLite y SQL Server. Contra SQL Server solo con `PREBIA_TEST_SQLSERVER=1`, en `tempdb` y un esquema temporal; verificadas por Claude, incluida la copia. **Probado en vivo por el usuario (2026-11-27):** esquema creado, historial copiado, `check_demo` muestra SQL Server, memoria y borrado funcionan y `lectura_indicadores` recibe permiso denegado en `historial`.
- Historial de los últimos `HISTORY_MAX_TURNS` mensajes por usuario. Se borra solo tras `HISTORY_RETENTION_DAYS` (30) días sin uso. En WhatsApp el usuario se identifica por su número, y en la web por un ID de sesión del navegador.
- También guarda el tipo de personal y la fecha del primer contacto (para calcular `es_recurrente`).
- **`es_recurrente` = el primer contacto fue en un día anterior** (hora de Colombia, UTC-5). Varias preguntas el mismo día no cuentan como recurrencia. Aprobado por el usuario como **propuesta**; Gestión Humana debe validarla (anotada en `docs/brechas_documentacion.md`, propuesta A).
- El usuario se guarda solo como **huella anónima** (HMAC-SHA256 con `USER_ID_SALT`), la misma que irá a `telefono_id`. Nunca se guarda el teléfono.
- `HISTORY_MAX_TURNS=6` = 6 mensajes (3 preguntas con su respuesta). Se guarda la respuesta sin el bloque JSON ni el aviso, y la pregunta sin el bloque [Contexto]. Los mensajes de error técnico no se guardan.
- Desde el paso 6, la pregunta se guardará ya enmascarada (cédulas y teléfonos).
- "Salir y borrar mis datos" (web) borra el historial y la sesión. Las métricas ya están anonimizadas y se conservan. Antes de borrar, el botón pide confirmación con este texto exacto: **"Se borrará tu conversación. Solo se conservan estadísticas anónimas de uso."**

### Métricas (SQL Server, con respaldo en archivo)

- Una fila por interacción. **Nunca se muestran al usuario.**
- Si SQL Server falla, la fila se escribe en `METRICS_FALLBACK_PATH` (JSONL) y `scripts/resend_metrics.py` la reenvía después. El bot sigue respondiendo.
- Campos **obligatorios (definidos por Gestión Humana)**:

| Campo | Valores / regla |
|---|---|
| `timestamp` | Fecha y hora de la interacción |
| `telefono_id` | Hash (con `USER_ID_SALT`) del teléfono; en web, del ID de sesión |
| `es_recurrente` | `true` si ese id ya tenía interacciones antes |
| `categoria_consulta` | `vinculacion_y_nomina` \| `creditos_y_condiciones` \| `auxilios_y_beneficios` \| `glosario_bp` \| `intranet_datos_sensibles` \| `escalamiento_gh` \| `fuera_de_alcance` \| `menu_saludo` |
| `tema_especifico` | Texto libre corto (ej. "retiro de cesantías", "crédito vivienda", "incapacidades") |
| `ruta_tomada` | `autoservicio_kb` \| `redirigido_intranet` \| `escalado_gh` \| `no_disponible` \| `menu` |
| `requirio_escalamiento` | `true` / `false` |
| `motivo_o_brecha` | Causa del escalamiento, ambigüedad o vacío en la documentación |

- `menu_saludo` / `menu` (saludos, menú y accesos rápidos sin pregunta) **sí se registran**. Los pone el enrutador.
- Campos adicionales: `canal`, `tipo_personal`, `sede`, `pregunta_enmascarada` (cédulas y teléfonos ocultos), `tiempo_respuesta_ms`, `modelo`, `error`.
- **Falla del modelo o respuesta cortada** (`finish_reason=length`): se responde `TECHNICAL_ERROR_MESSAGE` (aprobado, en `messages.py`: *"En este momento no puedo responder tu consulta. Por favor intenta de nuevo en unos minutos o escribe "asesor" para ver los contactos de Gestión Humana."*). Por eso el enrutador (paso 6) **debe reconocer la palabra "asesor"** como pedido de derivación, sin llamar al modelo (así funciona aunque el modelo esté caído). La métrica se registra con `ruta_tomada=no_disponible`, `motivo_o_brecha="fallo del modelo"` y el campo `error` lleno. Las vistas de brechas deben excluir las filas con `error`.
- **Quién clasifica:** el modelo devuelve la clasificación (categoría, tema, ruta, motivo) **en la misma llamada**, como un bloque JSON aparte de la respuesta. El código separa ese bloque antes de mostrar la respuesta. Si el JSON no es válido, se usan valores por defecto y se anota en `error`. En los casos que resuelve el enrutador, la clasificación la pone el código. `no_disponible` se detecta también comparando con el mensaje exacto de no disponibilidad.
- **Vistas SQL de indicadores:** consultas por día y categoría, % autoservicio vs. escalamiento, top temas, top brechas y usuarios recurrentes.
- Datos de conexión en el `.env`. Desde Docker se usa `host.docker.internal` con usuario y contraseña de SQL Server.
- **Implementación (paso 8):** base `ChatbotGH`, tabla `dbo.metricas_interacciones` y 6 vistas en `scripts/create_metrics_table.sql`. Las vistas son `vw_consultas_por_dia_categoria`, `vw_autoservicio_vs_escalamiento`, `vw_top_temas`, `vw_top_brechas`, `vw_usuarios_recurrentes` y `vw_uso_modelo_por_dia`.
  - PC del usuario: SQL Server 2022, instancia predeterminada `localhost`, **ODBC Driver 17**, autenticación de Windows (`METRICS_DB_USER` vacío). Docker (paso 11) necesitará un usuario SQL y la autenticación mixta.
  - Columnas extra: `atendido_por` (router/model), `tokens_entrada`, `tokens_salida`, `tokens_cache` y `costo_usd`.
  - "Consultas" en las vistas = todo menos `ruta_tomada='menu'`. Autoservicio = `autoservicio_kb` + `redirigido_intranet`. Aprobado por el usuario como **propuesta B** para validar con Gestión Humana (`docs/brechas_documentacion.md`).
  - `vw_top_brechas` solo cuenta filas del modelo sin `error`, porque los motivos fijos del enrutador no son brechas. Aprobado como **propuesta C** para validar con Gestión Humana.
  - Si SQL Server falla, la fila va al JSONL y no se reintenta durante 60 s, para no demorar a cada empleado. La conexión espera como máximo 3 s.
  - La métrica la registra `assistant.py` al final de cada interacción.

### Chat web Preb-IA (`app/static/`)

- **Portada:** "Hola, soy Preb-IA", "Así funciona" en 3 pasos y botones "Chatear aquí" (principal) / "Escribir por WhatsApp".
  - **WhatsApp en la portada (decisión del usuario, 28/11/2026):** el botón se ve siempre pero está **inactivo** hasta que Meta verifique la cuenta. No tiene enlace ni `wa.me`, lleva `aria-disabled="true"`, opacidad 0.55, `cursor: not-allowed` y borde punteado en el color primario.
  - Muestra la nota "Próximamente · en verificación con Meta" y el tooltip "El canal de WhatsApp está construido; se activará cuando Meta verifique la cuenta de la empresa.".
  - Sigue alcanzable con teclado, para que el lector de pantalla explique por qué no está disponible, pero no hace nada.
  - El JS ya no le pone enlace, aunque `/api/web/config` siga entregando `whatsapp_url`.
  - Con código de acceso vacío, el paso 1 dice "Entra con el botón «Chatear aquí»." (sin "o por WhatsApp").
- **Código de acceso** (`WEB_ACCESS_CODE`) antes de chatear. **Opcional** (decisión del usuario, 2026-11-27): si está vacío, "Chatear aquí" va directo al paso inicial y el paso 1 de "Así funciona" no menciona el código. Texto de la pantalla del código: "Escribe el código de acceso para esta demo."
- **Sin código para presentaciones (28/11/2026):** con `WEB_ACCESS_CODE` vacío, al arrancar se escribe en el log la advertencia "Chat web SIN código de acceso: úsalo solo para demostraciones." (`web.warn_if_no_access_code`).
- **Límite de mensajes del chat** (contra abusos, con o sin código): `WEB_MAX_MESSAGES_PER_HOUR=30` por sesión y 4 veces eso por IP, para que abrir sesiones nuevas no sirva para saltárselo (0 = sin límite). Al superarlo responde 429 con `WEB_RATE_LIMITED` (APROBADO: "Has enviado muchos mensajes seguidos. Espera unos minutos e inténtalo de nuevo.") y la página lo muestra. Se cuenta en memoria del proceso.
- **En producción**, el código de la demo no sería el control de acceso. Se reemplazaría por el inicio de sesión de la intranet de Prebel o se limitaría la página a la red de la empresa.
- **Paso inicial:** tipo de personal (Operativo, Impulso y mercado, Administrativo, Practicante) y sede (Productora, Comercial, Rionegro, Fuera de sede).
- **Accesos rápidos:** Nómina, Créditos, Auxilios, Mi BP, Hablar con alguien. "Mi BP" depende de la sede: Productora/Rionegro → Nathalia León; Comercial/fuera de sede → Laura Jaramillo.
- Indicador "escribiendo…", **etiqueta de categoría** y panel plegable **"Fuente oficial"** en cada respuesta (con datos del JSON de clasificación).
- **Micrófono** y **leer en voz alta** con Web Speech API (`es-CO`). Solo funcionan en Chrome/Edge y en HTTPS o localhost, así que si no hay soporte se ocultan los botones.
- **Alto contraste**, **"Salir y borrar mis datos"** y uso completo **con teclado** (foco visible, ARIA, orden lógico).
- Markdown de las respuestas sanitizado antes de mostrarlo. Librerías JS copiadas en el proyecto (sin CDN), para que funcione on-premise.
- **No usar el logo de Prebel.** Avatar **original** de Preb-IA (SVG propio).
- **Implementación 9a:**
  - `app/channels/web.py`:
    - `GET /api/web/config` entrega el enlace wa.me y las opciones.
    - `POST /api/web/session` valida `WEB_ACCESS_CODE` y entrega una sesión **firmada** (`id.firma`, HMAC con `USER_ID_SALT`), que el servidor comprueba sin guardarla.
    - Máximo 10 códigos errados por IP cada 15 minutos. Toma la IP de `X-Forwarded-For`, porque ngrok la pone ahí.
  - Página en `app/static/` (`index.html`, `css/preb-ia.css`, `js/app.js`, `img/avatar.svg`, `fonts/` con Roboto 400/500/700 y su licencia OFL).
  - El token, el tipo de personal y la sede se guardan en `sessionStorage` (se borran al cerrar la pestaña) y viajarán con cada mensaje.
  - `main.py` sirve la página en `/` y pone una CSP (Content-Security-Policy) que solo permite archivos propios; `/docs` queda excluido de la CSP.
  - El JS nunca usa `innerHTML`.
- **Implementación 9b:**
  - `POST /api/web/chat` exige `Authorization: Bearer <sesión>` y usa el mismo cerebro (`app/channels/deps.py`, compartido con `/dev`). El usuario del historial es `web:<id de sesión>`. La respuesta trae el Markdown, `notice`, la categoría con su nombre legible (null en el menú; `glosario_bp` se muestra como "Business Partner y conceptos"), las fuentes con el nombre legible del documento y los accesos rápidos.
  - `GET /api/web/config` trae también la bienvenida (`WEB_MENU` aprobado) y los accesos rápidos. La bienvenida se dibuja en la página y no genera métrica, porque el empleado aún no ha escrito nada.
  - Markdown con **marked 18.3.0** y limpieza con **DOMPurify 3.5.0**, copiadas en `app/static/vendor/` con sus licencias.
    - DOMPurify entrega nodos (`RETURN_DOM_FRAGMENT`), no texto HTML. Se prohíben `img`, `style`, formularios e `iframe`.
    - Los enlaces se abren en otra pestaña con `rel="noopener noreferrer"` y las tablas anchas se desplazan de lado.
  - La conversación se guarda en `sessionStorage` (últimos 60 mensajes), así que recargar no la borra.
  - Si falla la red, el mensaje vuelve a la caja para reintentar. Si la sesión no es válida (401), se pide entrar de nuevo.
  - Accesibilidad:
    - La conversación es `role="log"` y anuncia "Preb-IA está escribiendo…" con `role="status"`.
    - Cada mensaje lleva "Tú:" o "Preb-IA:" oculto para el lector de pantalla.
    - "Fuente oficial" usa `<details>` nativo, que funciona con teclado.
    - Enter envía y Shift+Enter hace una nueva línea.
- **Implementación 9c:**
  - **Salir y borrar mis datos:** botón en la barra superior, visible solo con sesión. Abre un `<dialog>` nativo con el texto exacto aprobado y el foco empieza en "Cancelar". `POST /api/web/forget` borra el historial y el perfil de `web:<sesión>` y la página borra su `sessionStorage`. Las métricas se conservan.
  - **Alto contraste:** botón con `aria-pressed`. Pone negro sobre blanco (21:1), bordes negros y foco con halo amarillo. Se recuerda en `localStorage`, porque es una preferencia de pantalla y no un dato personal.
  - **Voz (Web Speech API, `es-CO`):**
    - "Dictar" (`SpeechRecognition`) solo aparece si el navegador lo soporta y la página está en HTTPS o localhost. Llena la caja de texto pero no envía: la persona revisa antes.
    - "Escuchar respuesta" (`speechSynthesis`) aparece en cada mensaje del bot solo si hay soporte, y prefiere una voz `es-CO` (si no hay, otra en español).
  - **Teclado:** orden lógico (saltar al contenido → alto contraste → salir → cambiar → conversación → escuchar y enlaces → accesos rápidos → caja de texto → dictar → enviar) y foco visible también sobre la barra oscura.

### Identidad visual (de prebel.com)

- Tipografía **Roboto** (archivos locales, sin depender de Google Fonts).
- Colores: principal `#40637D`, encabezado `#072B3A`, texto `#55606B`, fondo `#E3DED8`, enlaces `#4D85AF`, acento coral `#F0907E` (**solo detalles, nunca texto**), apoyo `#73C1D7`, `#5FA390`, `#4E7470`.
- **Contraste WCAG AA verificado** (mínimo 4.5:1 en texto normal y 3:1 en texto grande o elementos de interfaz):

| Combinación | Ratio | Uso permitido |
|---|---|---|
| Texto `#55606B` sobre fondo `#E3DED8` / blanco | 4.80 / 6.42 | Texto normal ✅ |
| Encabezado `#072B3A` sobre fondo / blanco | 11.09 / 14.83 | Texto normal ✅ |
| Principal `#40637D` sobre fondo / blanco | 4.76 / 6.37 | Texto normal ✅ |
| Blanco sobre principal `#40637D` / encabezado `#072B3A` | 6.37 / 14.83 | Botones y barras ✅ |
| Blanco sobre apoyo `#4E7470` | 5.18 | Texto normal ✅ |
| Encabezado `#072B3A` sobre apoyo `#73C1D7` / coral `#F0907E` | 7.30 / 6.35 | Etiquetas ✅ |
| **Enlaces `#4D85AF`** sobre blanco / fondo | 3.97 / **2.97** | ⚠️ Solo texto grande o íconos sobre blanco. **Para enlaces dentro del texto usar `#40637D` subrayado.** |
| Coral `#F0907E` sobre blanco / fondo | 2.33 / 1.75 | ❌ Nunca como texto (solo detalles decorativos) |
| Blanco sobre `#5FA390` | 2.95 | ❌ No usar texto blanco sobre este verde |

## Modelo de lenguaje (LLM)

- **Modelo FINAL (decisión del usuario tras el paso 4): `anthropic/claude-haiku-5.5`** vía OpenRouter (de pago; el usuario tiene $10 de crédito).
- **Alternativa: `google/gemma-4-31b-it`** (de pago). La versión gratuita `:free` se descartó porque fallaba por saturación.
- `LLM_MAX_TOKENS=2500`. Con 1500, Haiku cortaba las respuestas largas.

### Comparación de modelos (paso 4), resumen para la presentación

Banco de 34 preguntas (`tests/banco_preguntas.json`), revisadas automáticamente: ruta, categoría, textos obligatorios y prohibidos, formato WhatsApp y errores.

| | Claude Haiku 5.5 | Gemma 4 31B |
|---|---|---|
| Resultado primera corrida | 28/34 (163/178 revisiones) | 32/34 (176/178 revisiones) |
| Repetición de las 6 afectadas (`LLM_MAX_TOKENS=2500`) | **6/6** (31/31 revisiones), 6,7 s prom. | — |
| Latencia promedio (máx.) | 4,8 s (7,6 s) | 3,3 s (8,4 s) |
| Costo por 100 consultas | ≈ $0,08 a $0,17 (según largo de respuesta) | ≈ $0,25 |
| Caché leído | 83 % a 100 % | 56 % (automático del proveedor, sin descuento efectivo) |
| Causa de los fallos | 5 respuestas **cortadas por `LLM_MAX_TOKENS=1500`** (no eran errores de contenido) + `credito_vivienda` (error del banco) | `credito_vivienda` (error del banco) + `traslado_eps` (**omitió el requisito de 1 año** de cotización) |
| Calidad del contenido | Más completo | Omite condiciones importantes |
| Caché de prompt | Sí (`cache_control`) | No disponible |
| Costo | ≈ 3 veces más barato que Gemma gracias al caché | Paga los ~35.000 tokens de entrada completos en cada consulta |

**Decisión:** Haiku 5.5 es más completo y unas 3 veces más barato con caché. Gemma queda como alternativa.

Ajustes tras la comparación:
- `LLM_MAX_TOKENS` subió de 1500 a 2500.
- El código detecta las respuestas cortadas (`finish_reason=length`) y **nunca las envía**: usa el mensaje de error aprobado y lo registra en `errors` y en las métricas.
- En WhatsApp, respuestas concisas.
- Se quitó "50 smlmv" de `credito_vivienda`, porque la pregunta solo pide tasa y plazo.
- `traslado_eps` sigue exigiendo "1 año".
- Paso 9b: se agregó el caso de seguimiento `auxilio_educativo_posgrado_seguimiento` (✅ 1/1 con Haiku 5.5, confirmado por el usuario) ("¿Y para posgrado?" después del auxilio educativo). Se espera no disponible y ninguna cifra del auxilio educativo, porque el documento no menciona posgrado. El banco ahora tiene **35 preguntas** y admite `preguntas_previas`: `compare_models` las hace antes, en la misma conversación, con un historial temporal.

Verificación final (2026-11-27): con `LLM_MAX_TOKENS=2500`, Haiku respondió completas las 6 preguntas afectadas (6/6). La primera consulta escribe el caché (≈ $0,005) y las siguientes lo leen (≈ $0,001 cada una).
- Cambiar de proveedor o de modelo = editar `LLM_BASE_URL`, `LLM_API_KEY` y `LLM_MODEL` en el `.env`.
- **Caché de prompt activo** (`LLM_PROMPT_CACHE=true`, desde el paso 3). El system prompt (instrucciones + 4 documentos, unos 35.000 tokens reales) se cachea. Claude y Gemini llevan la marca `cache_control`, que pone `llm_client.py`. OpenAI y DeepSeek cachean solos, y Gemma no tiene caché. Para no romper el caché, el contenido fijo va siempre primero y los datos de cada conversación (contexto, historial) van al final, en los mensajes de usuario. `/dev/ask` muestra `cached_tokens`, `cache_write_tokens` y `cost_usd`.
- **Nunca abrir ni leer el `.env` del usuario.** Las pruebas que llaman al modelo las ejecuta el usuario, salvo que autorice otra cosa.

## Docker (paso 11)

- `Dockerfile`:
  - Base `python:3.13-slim-bookworm`, porque Microsoft publica el driver ODBC para Debian 12.
  - Instala `msodbcsql18`, `unixodbc` y `libgssapi-krb5-2`. Sin esta última, el driver falla con "Can't open lib … file not found".
  - Corre con el usuario `prebia`, sin privilegios.
  - Copia solo `app`, `prompts`, `knowledge`, `scripts` y `requirements.txt`. `.dockerignore` excluye `.env`, `data/`, `.venv/`, `tests/` y `docs/`.
  - Tiene `HEALTHCHECK` sobre `/health` y arranca uvicorn con un solo proceso y `--proxy-headers`.
- `docker-compose.yml`:
  - Lee el mismo `.env` (`env_file`) y sobrescribe lo que cambia dentro de Docker:
    - `METRICS_DB_SERVER=host.docker.internal`, salvo que se defina `DOCKER_METRICS_DB_SERVER`.
    - Usuario SQL desde `DOCKER_METRICS_DB_USER` y `DOCKER_METRICS_DB_PASSWORD`.
    - `ODBC Driver 18`, porque la autenticación de Windows no sirve en Linux.
    - Rutas en `/app/data`.
    - `APP_ENV=production` por defecto (`DOCKER_APP_ENV`).
  - Volumen `./data:/app/data`, `extra_hosts` `host-gateway` y `restart: unless-stopped`.
- `scripts/create_sql_login.sql`: crea el login `chatbot_metricas` con **solo `INSERT`** sobre `dbo.metricas_interacciones`. La clave se pasa con `sqlcmd -v APP_PASSWORD=...` y nunca queda en el archivo.
- PC del usuario: SQL Server ya tiene modo mixto y TCP 1433, y el contenedor alcanza `host.docker.internal:1433`.
- Guía: `docs/guia_docker.md`.

## Stack técnico

- **Python 3.11+** (en el PC del usuario: 3.13), **FastAPI**
- **SQLite**: historial de conversación. **SQL Server**: **solo** métricas.
- **Docker** (despliegue on-premise) y **ngrok** (demo local)

## Estructura de carpetas (objetivo)

```
app/main.py, app/config.py
app/brain/      assistant, knowledge, llm_client, router, formatter, messages
app/storage/    history.py (SQLite), metrics.py (SQL Server + respaldo)
app/channels/   whatsapp.py, web.py
app/static/     portada y chat Preb-IA (html, css, js, avatar, fuentes)
prompts/        instrucciones_bot.md, formato_salida.md
scripts/        create_metrics_table.sql (tabla + vistas), resend_metrics.py
tests/          banco_preguntas.json + pruebas automáticas (pytest)
docs/           brechas_documentacion.md, guia_whatsapp.md, guia_docker.md, guion_demo.md, ícono 1024
README.md, Dockerfile, docker-compose.yml, .dockerignore
data/           (no se sube) history.db, metrics_fallback.jsonl
```

## Orden de construcción (cada paso se prueba antes de seguir)

| Paso | Qué | Estado |
|---|---|---|
| 0 | Entorno: venv, git, `.gitignore`, `.env.example` | ✅ Hecho |
| 1 | Esqueleto FastAPI con `/health` | ✅ Hecho |
| 2 | Conexión al modelo (`llm_client.py`) | ✅ Hecho (ping OK con Claude Haiku 5.5) |
| 3 | Cerebro mínimo + JSON de clasificación (`formato_salida.md`) + caché de prompt | ✅ Hecho (5 pruebas reales OK; falta verificar en vivo la regla de contextos y el caché) |
| 4 | Banco de preguntas de prueba + comparación Claude Haiku 5.5 vs. Gemma 4 31B | ✅ Hecho (Haiku 5.5 elegido; 6/6 en la repetición con 2500 tokens) |
| 5 | Memoria SQLite + tipo de personal + sede + recurrencia | ✅ Hecho (49 pruebas OK y prueba en vivo del usuario OK) |
| 6 | Enrutador: menú, derivación, datos sensibles, enmascarado | ✅ Hecho (prueba en vivo OK, textos aprobados, practicante agregado) |
| 7 | Formato por canal + aviso final | ✅ Hecho (prueba en vivo OK; aviso solo en respuestas del modelo) |
| 8 | Métricas SQL Server + respaldo + vistas | ✅ Hecho (prueba en vivo OK: filas en SQL Server, respaldo y reenvío) |
| 9 | Chat web Preb-IA: (a) portada, acceso, tipo de personal y sede; (b) chat, accesos rápidos, etiqueta y fuente; (c) voz, alto contraste, teclado, borrar datos | ✅ Hecho: (a), (b) y (c) probados en vivo y textos aprobados |
| 10 | WhatsApp (número de prueba de Meta + ngrok) | 🟡 Código listo (235 pruebas OK). En vivo: webhook verificado, app publicada, los mensajes del celular llegan y el bot responde. **Entrega pendiente:** Meta acepta el envío pero falla con **131031 "Business Account locked"**, un bloqueo de Meta que el usuario está resolviendo aparte. Falta: entrega en el celular, pruebas de la guía y de "borrar mis datos", y aprobación de los 3 textos de borrado |
| 11 | Docker | ✅ Hecho: el contenedor queda healthy con la configuración del usuario y la métrica del chat web llega a SQL Server desde Docker (confirmado por el usuario) |
| 12 | Ensayo de la demo + README | 🟡 Listos `README.md`, `docs/guion_demo.md` y `scripts/check_demo.py` (probado con la configuración real: todo ✅ salvo WhatsApp BLOCKED por Meta e INTRANET_URL de ejemplo). Falta el ensayo con cronómetro del usuario |

## Convenciones de código

- **Código en inglés:** nombres de variables, funciones, clases, archivos y módulos.
- **Comentarios y textos para el usuario en español.**
- **Nunca poner claves ni secretos en el código.** Todo va en `.env` (en `.gitignore`). Mantener `.env.example` actualizado como plantilla, sin datos reales.
- Entorno virtual en `.venv/`. Las dependencias van en `requirements.txt`.

## Cómo trabajar con el usuario

El usuario es **principiante en desarrollo de aplicaciones**. Por eso:

1. **Explica cada paso en lenguaje simple.** Si usas un término técnico (webhook, endpoint, contenedor, variable de entorno…), explícalo brevemente la primera vez.
2. **Di siempre cómo probar lo que hiciste:** comandos exactos para **PowerShell**, qué resultado debería ver y qué hacer si algo falla.
3. Avanza en pasos pequeños y verificables. Al terminar un paso, actualiza su estado en la tabla de arriba.
