# Brechas encontradas en la documentación de Gestión Humana

**Para:** Gestión Humana de Prebel S.A.S. BIC
**Contexto:** al preparar el chatbot Preb-IA revisamos los documentos que serán su base de conocimiento. El chatbot responde únicamente con lo que dicen estos documentos, así que cualquier contradicción o error en ellos se convierte en una respuesta incorrecta. Estos son los puntos que necesitamos que Gestión Humana aclare o corrija.

---

## 1. Plazos de incapacidad: 5 días hábiles (regla general) y 3 días hábiles (auxilio)

Los documentos dan dos plazos distintos. Según nuestra lectura, **corresponden a contextos distintos**, no son una contradicción:

| Contexto | Documento | Texto |
|---|---|---|
| **Regla general:** entrega de cualquier incapacidad a la compañía | `Vinculación_y_nomina_20260310.md` (sección 8. Incapacidades) | "…deberán hacerla llegar a la compañía, a través de los medios dispuestos en máximo **5 días hábiles** después de la ocurrencia del evento que originó la incapacidad." |
| **Requisito del auxilio de incapacidad** (beneficio extralegal) | `Auxilios_y_beneficios_Prebel_20260310.md` (Auxilio de incapacidad) | "El certificado de incapacidad debe presentarse a la compañía dentro de los **3 días hábiles** siguientes a su expedición por parte de la EPS." |

**Cómo responde el chatbot:** presenta cada plazo con su contexto, sin mezclarlos. En una prueba anterior el chatbot los mezcló como si los dos aplicaran igual, y por eso agregamos esta regla al prompt.

**Riesgo:** el texto no deja explícita la diferencia. Un empleado o el propio chatbot podrían confundir los plazos. Además, cada plazo se cuenta desde un momento distinto: uno desde la **ocurrencia del evento** y el otro desde la **expedición por parte de la EPS**.

**Qué necesitamos que Gestión Humana confirme:**
- Que nuestra lectura es correcta: 5 días hábiles es la regla general y 3 días hábiles es el requisito para acceder al auxilio.
- Desde qué momento se cuenta cada plazo.
- Que, si es así, cada documento lo diga explícitamente. Por ejemplo: "Para acceder al auxilio de incapacidad, el certificado debe presentarse dentro de los 3 días hábiles…".

**Relacionado:** los canales para reportar incapacidades también son distintos en cada documento:

- *Auxilios* usa las siglas PA, PO, PI y PP, que no se explican en ningún documento. Indica el WhatsApp corporativo para "PI" y el correo de Lucía Mejía para "PP".
- *Vinculación y nómina* indica que el personal de impulso y mercadeo puede usar ese correo **o** el WhatsApp.

**Qué necesitamos:** qué significa cada sigla y cuál es el canal correcto para cada tipo de personal.

## 2. Nombre y correo de Lucía Mejía

- El nombre aparece como **"Lucía Mejía"**, en *Auxilios*, en la sección "¿A quién puedo solicitar información sobre los auxilios…?".
- El correo aparece siempre como **`lucia.mejias@prebel.com.co`**, con "s" al final. Está en *Auxilios* (auxilio de incapacidad) y en *Vinculación y nómina* (cesantías, traslado a Colpensiones e incapacidades).

**Impacto:** si el correo correcto es `lucia.mejia@` (sin "s"), los empleados estarían enviando sus documentos de cesantías e incapacidades a una dirección equivocada.

**Qué necesitamos:** confirmar el nombre y el correo correctos.

## 3. Tabla de requisitos para el retiro de cesantías mal formada

En `Vinculación_y_nomina_20260310.md`, sección "2. Requisitos retiro de cesantías", la tabla parece copiada de un PDF y quedó partida:

- Está dividida en **5 tablas separadas**, que se cortan a mitad de frase. Por ejemplo, "Certificado del inmueble o matricula" queda en una tabla e "inmobiliaria (No debe superar el mes de vigencia)" en la siguiente.
- Hay celdas vacías que solo sirven de relleno.
- La última parte, sobre el retiro de cesantías para estudio cuando la matrícula es para hijos, quedó repartida en columnas que no corresponden.
- Los motivos usan formatos mezclados: "Compra de vivienda" va en cursiva y los demás en negrita.

**Impacto:** el chatbot puede mezclar requisitos de un motivo con otro, o dejar requisitos incompletos. Esta sección es una de las más consultadas.

**Qué necesitamos:** una versión limpia de esta sección, con cada motivo (compra de vivienda, reforma de vivienda, impuesto predial, crédito hipotecario, gastos notariales y estudio) y su lista completa de requisitos. Puede ser una lista simple, no hace falta que sea una tabla.

---

## Observaciones menores

| # | Observación | Documento |
|---|---|---|
| 4 | El nombre del tipo de personal varía: "Impulso y mercado", "Impulso y Mercadeo", "Impuso y mercado" (con error de escritura). Conviene unificarlo, porque el chatbot pregunta al empleado su tipo de personal. | *Vinculación y nómina*, *Auxilios* |
| 5 | La numeración salta de la sección 9 a la 11: no hay sección 10. ¿Falta algún tema? | *Vinculación y nómina* |
| 6 | Se menciona la Prebelnet varias veces (certificados, vacaciones, incapacidades), pero ningún documento incluye su enlace. | Varios |
| 7 | El glosario no tiene título y varias definiciones se dirigen a líderes ("Como líder, tu misión…"). Conviene confirmar si el chatbot debe responder esos temas a todos los empleados. | *Glosario Business Partner* |
| 8 | Los practicantes aparecen solo en dos lugares: el contacto de nómina de *Auxilios* ("Personal Practicante: Lucía Mejía") y el reporte de incapacidades ("PP: reportar al correo lucia.mejias@prebel.com.co"). El chatbot ya los trata como un tipo de personal aparte, pero los documentos **no dicen quién atiende sus certificados laborales, sus inclusiones en la EPS ni dónde consultan sus días de vacaciones**. Mientras tanto, el chatbot les muestra el contacto de nómina (Lucía Mejía). | *Auxilios*, *Vinculación y nómina* |
| 9 | El glosario nombra a las Business Partner (Nathalia León y Laura Jaramillo), pero no da su correo ni su teléfono. El acceso rápido "Mi BP" solo puede mostrar el nombre. | *Glosario Business Partner* |
| 10 | En la tabla de días de vacaciones, "linda Salamanca" está en minúscula y la frase de la nómina operativa ("…la puedes hacer con ellos") no tiene punto final. El chatbot copia el texto tal cual, así que el error se ve en la respuesta. | *Vinculación y nómina* → 7 |

---

## Propuestas del chatbot para que Gestión Humana valide

| # | Propuesta | Por qué |
|---|---|---|
| A | **Usuario recurrente** (`es_recurrente`) = la persona tuvo su primer contacto con el chatbot **en un día anterior** (hora de Colombia). Varias preguntas el mismo día cuentan como una sola visita. | Si contara cualquier interacción previa, la segunda pregunta de una misma conversación ya saldría como "recurrente" y el indicador no mostraría quién vuelve. |
| B | **Autoservicio** (indicador "% autoservicio vs. escalamiento") = consultas respondidas con los documentos **más** las redirigidas a la intranet (datos personales como salario o desprendibles). Los saludos y el menú no cuentan como consultas. | En ambos casos el empleado resolvió sin que una persona de Gestión Humana interviniera. |
| C | **Brechas** (indicador "top brechas") = solo los vacíos, ambigüedades o contradicciones que reporta el modelo al responder. No cuentan las fallas técnicas ni los motivos fijos del chatbot ("pidió hablar con una persona", "dato personal"). | Así el indicador muestra lo que falta o sobra en los documentos, no el uso normal del chatbot. |

Mientras Gestión Humana responde, **los documentos originales no se modifican**. El chatbot seguirá usando el texto tal como está.
