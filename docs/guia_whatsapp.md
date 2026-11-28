# Guía: conectar Preb-IA a WhatsApp (número de prueba de Meta + ngrok)

Esta guía conecta el chatbot que corre en tu computador con WhatsApp. Sirve para la demo y, con pocos cambios (ver el final), para la línea real de Prebel.

**Cómo funciona:** cuando alguien escribe al número del bot, Meta envía un aviso (*webhook*) a una dirección de internet. **ngrok** crea esa dirección pública (`https://…ngrok-free.app`) y la conecta con tu computador (`localhost:8000`). El bot responde usando la API de WhatsApp.

```
Celular ──WhatsApp──► Meta ──aviso (webhook)──► ngrok ──► tu PC: /webhook/whatsapp
   ▲                                                              │
   └──────────── respuesta (API de WhatsApp) ◄────────────────────┘
```

---

## 1. Crear la app en Meta for Developers (una sola vez)

1. Entra a <https://developers.facebook.com> con tu cuenta de Facebook y acepta ser desarrollador si te lo pide.
2. **Mis apps → Crear app**. Elige el caso de uso **"Conectarse con clientes a través de WhatsApp"** (o tipo **Empresa** si te lo pregunta) y ponle un nombre, por ejemplo *Preb-IA demo*.
3. En el panel de la app, abre **WhatsApp → Configuración de la API** (*API Setup*). Meta crea un **número de prueba** gratuito.

## 2. Copiar los datos al `.env`

En **WhatsApp → Configuración de la API**:

| Dato en Meta | Variable del `.env` |
|---|---|
| **Token de acceso temporal** (*Temporary access token*). Dura 24 horas. | `WHATSAPP_ACCESS_TOKEN` |
| **Identificador del número de teléfono** (*Phone number ID*). No es el número, es un código largo. | `WHATSAPP_PHONE_NUMBER_ID` |
| La versión que aparece en el ejemplo de `curl` (por ejemplo `v23.0`). | `WHATSAPP_API_VERSION` |

En **Configuración de la app → Básica** (*App settings → Basic*):

| Dato en Meta | Variable del `.env` |
|---|---|
| **Clave secreta de la app** (*App secret*, botón "Mostrar") | `WHATSAPP_APP_SECRET` |

Además **inventa** una palabra secreta (sin espacios), por ejemplo `prebia-verifica-2026`, y ponla en `WHATSAPP_VERIFY_TOKEN`. La misma palabra la escribirás en Meta en el paso 5.

> El token temporal vence cada 24 horas. Si el bot deja de responder y en la terminal ves `Meta respondió 401`, genera uno nuevo en *Configuración de la API* y cámbialo en el `.env` (y reinicia uvicorn).

## 3. Registrar tu celular como destinatario de prueba

El número de prueba **solo puede escribir a números registrados** (máximo 5).

En **WhatsApp → Configuración de la API → Para** (*To*): **Administrar lista de números de teléfono** → agrega tu celular con +57 → escribe el código que te llega por WhatsApp.

Para comprobarlo, usa el botón **Enviar mensaje** de esa página: te debe llegar un "Hello World" de Meta.

## 4. Abrir el túnel con ngrok

1. Crea una cuenta gratis en <https://ngrok.com> y descarga ngrok para Windows (o instálalo con `winget install ngrok.ngrok`).
2. Copia tu *authtoken* desde el panel de ngrok (**Your Authtoken**) y ejecútalo una sola vez:
   ```powershell
   ngrok config add-authtoken PEGA-AQUI-TU-AUTHTOKEN
   ```
3. En el panel de ngrok, **Domains**: reclama tu **dominio fijo gratuito** (algo como `nombre-aleatorio.ngrok-free.app`). Con dominio fijo, la dirección no cambia y no hay que reconfigurar Meta cada vez.
4. Con uvicorn corriendo en otra terminal (`uvicorn app.main:app --reload`), abre el túnel:
   ```powershell
   ngrok http 8000 --url=https://TU-DOMINIO.ngrok-free.app
   ```
   (En versiones antiguas de ngrok la opción se llama `--domain=TU-DOMINIO.ngrok-free.app`.)
5. Comprueba en el navegador: `https://TU-DOMINIO.ngrok-free.app/health` debe mostrar `{"status":"ok",...}`. La primera vez ngrok muestra una página de aviso ("You are about to visit…"): pulsa **Visit Site**. Esa página no afecta a Meta.

## 5. Configurar el webhook en Meta

En **WhatsApp → Configuración** (*Configuration*) → **Webhook → Editar**:

- **URL de devolución de llamada** (*Callback URL*): `https://TU-DOMINIO.ngrok-free.app/webhook/whatsapp`
- **Token de verificación** (*Verify token*): la palabra que inventaste en `WHATSAPP_VERIFY_TOKEN`.
- Pulsa **Verificar y guardar**. En la terminal de uvicorn debe aparecer `Webhook de WhatsApp verificado por Meta.`

Luego, en **Campos del webhook** (*Webhook fields*), **suscríbete a `messages`**. Sin esto, Meta no envía los mensajes.

## 6. Probar

Escribe desde tu celular al número de prueba (el que aparece en *Configuración de la API → De*):

1. `hola` → el bot pregunta tu tipo de personal (1 a 4).
2. `3` → muestra el menú numerado.
3. `asesor` → contactos de la nómina administrativa.
4. `¿Cómo retiro mis cesantías para vivienda?` → respuesta con *negrita de un asterisco*, sin tablas, y el aviso de IA al final.
5. Envía una nota de voz → "Por ahora solo puedo leer mensajes de texto…".

En la terminal de uvicorn verás líneas como `Respondido a 5730…4567 (model, 6200 ms)`. El número nunca aparece completo en los registros.

## Problemas frecuentes

| Síntoma | Causa probable |
|---|---|
| "Verificar y guardar" falla | uvicorn o ngrok no están corriendo, la URL no termina en `/webhook/whatsapp`, o la palabra no coincide con `WHATSAPP_VERIFY_TOKEN`. |
| Escribo y no pasa nada; en uvicorn no aparece nada | Falta suscribirse al campo `messages` (paso 5) o ngrok se cerró. |
| En uvicorn: `FALLÓ: código 131031 · Business Account locked` | Meta bloqueó una entidad (número, cuenta de WhatsApp Business, portafolio comercial o app). Ejecuta `python -m scripts.whatsapp_health <WABA_ID>` para ver cuál y por qué, y sigue la solución que propone Meta. |
| El botón "Probar" de Meta llega (200), pero los mensajes del celular no | La cuenta de WhatsApp Business (WABA) no está suscrita a la app. Ejecuta `python -m scripts.whatsapp_subscribe <WABA_ID>` (el WABA ID está en *Configuración de la API*). |
| En uvicorn: `firma inválida` | `WHATSAPP_APP_SECRET` no es la clave secreta de **esta** app. |
| En uvicorn: `Meta respondió 401` | Venció el token temporal (24 h): genera uno nuevo. |
| En uvicorn: `Meta respondió 400 … recipient` | Tu celular no está en la lista de destinatarios de prueba (paso 3). |
| `503 WhatsApp no está configurado` | Faltan `WHATSAPP_ACCESS_TOKEN` o `WHATSAPP_PHONE_NUMBER_ID` en el `.env`. |

## Después: la línea real de Prebel (si se aprueba)

- Agregar la línea de Prebel en **WhatsApp → Números de teléfono**. Necesita verificar el negocio en Meta Business y la línea no puede estar usándose en la app de WhatsApp normal.
- Cambiar el token temporal por un **token permanente** de un *usuario del sistema* (Meta Business → Configuración del negocio → Usuarios del sistema).
- En el servidor de Prebel no se usa ngrok: la URL del webhook será un dominio propio con HTTPS.
- Activar el botón "Escribir por WhatsApp" de la portada web. Hoy se muestra inactivo ("Próximamente · en verificación con Meta"): habrá que volver a darle el enlace `wa.me` con `WHATSAPP_PUBLIC_NUMBER`.

---

## Demo con Twilio Sandbox

**Para qué:** mientras Meta bloquee la entrega (error 131031), puedes mostrar Preb-IA en WhatsApp usando el **Sandbox de Twilio**: un número de WhatsApp de pruebas que Twilio comparte con sus desarrolladores. El canal de Meta no se toca; los dos pueden estar activos a la vez.

**Cómo funciona:** escribes desde tu celular al número del Sandbox → Twilio avisa a tu servidor (por ngrok) en `/webhook/twilio` → Preb-IA responde con el mismo cerebro → Twilio te entrega la respuesta en WhatsApp.

```
Celular ──WhatsApp──► Twilio Sandbox ──aviso──► ngrok ──► tu PC: /webhook/twilio
   ▲                                                            │
   └──────────── respuesta (en la misma llamada, TwiML) ◄───────┘
```

### 1. Crear la cuenta (una sola vez)

1. Entra a <https://www.twilio.com/try-twilio> y crea una cuenta gratuita (pide verificar tu correo y tu celular).
2. En la **Twilio Console** (la página principal al entrar), busca el recuadro **Account Info**. Ahí están:
   - **Account SID** (empieza por `AC…`).
   - **Auth Token** (pulsa "Show" para verlo). Es una clave secreta: solo va en tu `.env`.

### 2. Activar el Sandbox de WhatsApp

1. En el menú de la izquierda: **Messaging → Try it out → Send a WhatsApp message**.
2. Acepta las condiciones si te las pide. Verás el **número del Sandbox** (por ejemplo `+1 415 523 8886`) y un **código para unirte**, del tipo `join palabra-palabra`.

### 3. Unir tu celular al Sandbox ("join")

1. Desde tu WhatsApp, escribe al número del Sandbox el mensaje exacto que te muestra Twilio, por ejemplo: `join palabra-palabra`.
2. Twilio responde confirmando que te uniste.
3. **La unión dura 3 días.** Pasado ese tiempo (o si Twilio te dice que la sesión expiró), vuelve a enviar el mismo `join …`. Cada persona que vaya a probar en la demo debe hacer este paso desde su celular.

### 4. Pegar la URL de ngrok en Twilio

1. Arranca la app (Docker o uvicorn) y ngrok:
   ```powershell
   ngrok http 8000 --url=https://chivalry-voice-both.ngrok-free.dev
   ```
2. En Twilio: **Messaging → Try it out → Send a WhatsApp message → pestaña Sandbox settings**.
3. En **"When a message comes in"** pega exactamente:
   ```
   https://chivalry-voice-both.ngrok-free.dev/webhook/twilio
   ```
   y en **Method** elige **POST**. Guarda (**Save**).

### 5. Agregar al `.env`

```
TWILIO_ENABLED=true
TWILIO_ACCOUNT_SID=ACxxxxxxxx (tu Account SID)
TWILIO_AUTH_TOKEN=(tu Auth Token)
TWILIO_WEBHOOK_URL=https://chivalry-voice-both.ngrok-free.dev/webhook/twilio
```

**Importante:** `TWILIO_WEBHOOK_URL` debe ser **idéntica, letra por letra**, a la que pegaste en Twilio (https, sin `/` al final). Twilio firma cada aviso usando esa URL; si no coinciden, el bot responde **403** (firma inválida) y no contesta.

Reinicia la app para que tome los cambios (`docker compose up -d --build` la primera vez, porque se agregó una librería; luego basta `docker compose up -d`).

### 6. Probar

Escribe al número del Sandbox:

1. `hola` → pregunta tu tipo de personal.
2. `3` → menú numerado.
3. `¿Cómo retiro mis cesantías para vivienda?` → respuesta con *negrita* y el aviso de IA al final.
4. `asesor` → contactos de Gestión Humana.
5. Una foto → "Por ahora solo puedo leer mensajes de texto…".
6. `borrar mis datos` → confirmación; responde `SI` → borrado.

En la terminal (`docker compose logs -f`) verás `Twilio: respondido a 5730…4567 (…)`. En SQL Server, esas métricas quedan con **canal = `whatsapp_twilio`**, separadas de las de Meta.

### Problemas frecuentes (Twilio)

| Síntoma | Causa probable |
|---|---|
| El bot no responde y en la terminal aparece `firma inválida` | `TWILIO_WEBHOOK_URL` no es idéntica a la URL del Sandbox, o el `TWILIO_AUTH_TOKEN` no es el de esta cuenta. |
| `POST /webhook/twilio 404` | `TWILIO_ENABLED` no está en `true` o no reiniciaste la app. |
| Twilio dice que no estás unido / no llega nada | Pasaron los 3 días: vuelve a enviar `join …`. |
| Las métricas de Twilio van al archivo de respaldo | La base no acepta todavía el canal nuevo: vuelve a ejecutar `scripts\create_metrics_table.sql` (ver abajo). |
| Respuestas muy largas tardan y no llegan | Twilio espera máximo 15 segundos. Repite la pregunta o pide un tema más concreto. |

### Una sola vez: habilitar el canal en SQL Server

La tabla de métricas solo aceptaba los canales `whatsapp` y `web`. Vuelve a ejecutar el script (no borra datos):

```powershell
sqlcmd -S localhost -E -f 65001 -i scripts\create_metrics_table.sql
```

Debe mostrar `Canal whatsapp_twilio habilitado en las métricas.`

### Nota: cuenta Twilio "Limited trial" (sin webhook) — polling pendiente

Con el plan gratuito **Limited trial** no se puede configurar el webhook del Sandbox. Se probó la alternativa de consultar la API periódicamente (*polling*) con `scripts/twilio_trial_check.py`, pero **esta cuenta no registra los mensajes entrantes**: aunque se envíe `join twilio-trial` desde el celular, los *Logs* de Twilio quedan vacíos. Por eso el lector periódico (`twilio_poller`) **quedó pendiente** y no se construyó.

- `python -m scripts.twilio_trial_check --solo-listar` sirve para comprobar si la cuenta ya registra mensajes entrantes (por ejemplo, tras pasar a una cuenta de pago).
- Si eso cambia, el siguiente paso sería el lector periódico; mientras tanto, la demo de WhatsApp va por el webhook de Twilio (`/webhook/twilio`, requiere una cuenta que permita configurarlo) o por el video de respaldo.
