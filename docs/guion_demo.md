# Guion de la demo de Preb-IA para Prebel

Duración sugerida: **15–20 minutos** + preguntas. Público: Gestión Humana de Prebel (y quizá TI).

**Mensaje central:** los empleados no saben a quién preguntar sus trámites de Gestión Humana. Preb-IA responde al instante por WhatsApp y web, **solo con los documentos oficiales**, dice a quién acudir cuando no sabe, y le entrega a Gestión Humana métricas para mejorar la documentación.

---

## A. El día anterior

- [ ] El token temporal de WhatsApp dura **24 horas**: genera uno nuevo la mañana de la demo (WhatsApp → Configuración de la API) y cámbialo en el `.env`.
- [ ] Revisa que el bloqueo de Meta (131031) esté resuelto: `python -m scripts.whatsapp_health 978582708266959`. Si sigue bloqueado, la demo de WhatsApp va con el **video de respaldo** (ver E).
- [ ] Graba un video corto de respaldo de cada canal funcionando (web y, si es posible, WhatsApp).
- [ ] Limpia la conversación de prueba: en la web, "Salir y borrar mis datos"; en WhatsApp, "borrar mis datos".
- [ ] Deja abiertas en SQL Server Management Studio (SSMS) las consultas de la sección D.
- [ ] Ensaya el guion completo con cronómetro y anota los tiempos en la tabla de la sección F.

## B. 30 minutos antes

1. Arranca la app (Docker o local):
   ```powershell
   docker compose up -d
   ```
2. Arranca el túnel:
   ```powershell
   ngrok http 8000 --url=https://chivalry-voice-both.ngrok-free.dev
   ```
3. Revisa todo de una vez:
   ```powershell
   python -m scripts.check_demo --url https://chivalry-voice-both.ngrok-free.dev --modelo
   ```
   Todo debe salir en ✅ (los ⚠️ se pueden explicar; los ❌ se resuelven antes de empezar).
4. Abre en el navegador (Chrome o Edge) `https://chivalry-voice-both.ngrok-free.dev` y pulsa "Visit Site" en el aviso de ngrok, para que no aparezca frente al público.
5. Ten el celular con WhatsApp abierto en el chat del bot y el micrófono del computador probado.

## C. Recorrido (lo que se muestra y qué decir)

| # | Acción | Qué debe pasar | Qué destacar |
|---|---|---|---|
| 1 | Abrir la portada | "Hola, soy Preb-IA", "Así funciona", botones web y WhatsApp | Colores de Prebel, avatar propio (sin logo de Prebel), accesible |
| 2 | "Chatear aquí" → elegir **Administrativo** y **Comercial** | Bienvenida y accesos rápidos | Responde según el tipo de personal y la sede |
| 3 | Escribir: *¿Cuáles son los requisitos para retirar cesantías por compra de vivienda?* | Lista de requisitos, etiqueta "Vinculación y nómina", aviso de IA | Abrir **"Fuente oficial"**: cada respuesta dice de qué documento sale |
| 4 | Escribir: *¿Cuánto pagan de auxilio educativo por cada nivel de estudio?* | Tabla con los montos | Cifras exactas del documento |
| 5 | Escribir: *¿Cuál es el salario mínimo actual?* | "Lo siento, esa información no está disponible…" | **Regla de oro:** no inventa ni busca en internet |
| 6 | Escribir: *¿En cuántos días debo entregar mi incapacidad? ¿Y qué necesito para el auxilio de incapacidad?* | 5 días hábiles (regla general) y 3 días hábiles (auxilio), cada uno con su contexto | Puente a las **brechas de documentación** (sección D) |
| 7 | Botón **Mi BP** | Laura Jaramillo (sede Comercial) | Resuelto sin IA, al instante |
| 8 | Escribir: *¿Cuánto gano?* | Mensaje de privacidad con el enlace a la intranet | No accede a datos personales |
| 9 | Escribir: *Mi cédula es 1.036.123.456, ¿cómo pido un certificado laboral?* | Respuesta con el contacto de certificados | Después, en SSMS: la pregunta se guardó como "[cédula oculta]" |
| 10 | Botón **Hablar con alguien** | Contactos de la nómina administrativa y de Bienestar | Escalamiento claro cuando el bot no basta |
| 11 | **Dictar** una pregunta y **Escuchar respuesta** | La voz llena la caja; la respuesta se lee en voz alta | Inclusión: personal operativo, baja visión |
| 12 | **Alto contraste** | Negro sobre blanco | Accesibilidad (WCAG AA) |
| 13 | WhatsApp (celular, proyectado o en video): *hola* → *3* → una pregunta → *asesor* | Pregunta el tipo de personal, menú numerado, respuesta sin tablas | Mismo cerebro, dos canales |
| 14 | WhatsApp: *borrar mis datos* → *SÍ* | Confirmación y borrado | Ley 1581: el usuario controla sus datos; política en `/privacidad` |
| 15 | Web: **Salir y borrar mis datos** | Confirmación y vuelta a la portada | Lo mismo en la web |

## D. Lo que gana Gestión Humana (SSMS)

```sql
USE ChatbotGH;
SELECT * FROM dbo.vw_autoservicio_vs_escalamiento ORDER BY fecha DESC;   -- % resuelto sin intervención
SELECT * FROM dbo.vw_top_temas ORDER BY total DESC;                      -- qué preguntan más
SELECT * FROM dbo.vw_top_brechas ORDER BY total DESC;                    -- vacíos en los documentos
SELECT * FROM dbo.vw_uso_modelo_por_dia ORDER BY fecha DESC;              -- costo y tiempos
SELECT TOP 5 [timestamp], canal, categoria_consulta, pregunta_enmascarada
FROM dbo.metricas_interacciones ORDER BY id DESC;                         -- cédula oculta (paso 9 del recorrido)
```

Y mostrar `docs/brechas_documentacion.md`: contradicciones encontradas en los documentos y las propuestas A, B y C para validar.

**Cifras para la presentación** (de la comparación de modelos, paso 4):

- Modelo: Claude Haiku 5.5 vía OpenRouter, elegido frente a Gemma 4 31B por ser **más completo y unas 3 veces más barato** gracias al caché.
- Costo: **≈ USD 0,08–0,17 por cada 100 consultas**. Latencia promedio ≈ 5–7 s.
- Banco de 35 preguntas de prueba con revisión automática; más de 240 pruebas automáticas del código.

## E. Plan B

| Si pasa esto… | Hacer esto |
|---|---|
| WhatsApp sigue bloqueado por Meta (131031) | Mostrar el video de respaldo y hacer el mismo flujo en `/docs` → `/dev/ask` con `"channel": "whatsapp"` (requiere `DOCKER_APP_ENV=development` o uvicorn local) |
| ngrok no conecta | Usar `http://localhost:8000` en el computador (la voz funciona en localhost) |
| El modelo no responde | Se ve el mensaje de error aprobado. Mostrar que **"asesor", Mi BP, menú y datos sensibles siguen funcionando** sin modelo |
| Internet lento | Preguntas de los pasos 7, 8 y 10 (instantáneas, sin modelo) mientras se recupera |

## F. Registro del ensayo

| Fecha | Duración total | Pasos con problema | Qué se ajustó |
|---|---|---|---|
| | | | |

## G. Cierre: próximos pasos si Prebel aprueba

1. Gestión Humana valida las propuestas A, B y C y corrige las brechas de los documentos.
2. Línea de WhatsApp de Prebel (número propio verificado y token permanente).
3. Despliegue en el servidor de Prebel con Docker, detrás de su HTTPS, y acceso con el inicio de sesión de la intranet o solo desde la red de la empresa.
4. Enlace real de la Prebelnet (`INTRANET_URL`).
