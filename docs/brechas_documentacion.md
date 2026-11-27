# Brechas encontradas en la documentación de Gestión Humana

**Para:** Gestión Humana de Prebel S.A.S. BIC
**Contexto:** al preparar el chatbot Preb-IA revisamos los documentos que serán su base de conocimiento. El chatbot responde únicamente con lo que dicen estos documentos, así que cualquier contradicción o error en ellos se convierte en una respuesta incorrecta. Estos son los puntos que necesitamos que Gestión Humana aclare o corrija.

---

## 1. Plazo para presentar incapacidades: ¿3 o 5 días hábiles?

Los dos documentos tienen la misma fecha (10/03/2026), pero dan plazos distintos:

| Documento | Texto |
|---|---|
| `Auxilios_y_beneficios_Prebel_20260310.md` (Auxilio de incapacidad) | "El certificado de incapacidad debe presentarse a la compañía dentro de los **3 días hábiles** siguientes a su expedición por parte de la EPS." |
| `Vinculación_y_nomina_20260310.md` (sección 8. Incapacidades) | "…deberán hacerla llegar a la compañía, a través de los medios dispuestos en máximo **5 días hábiles** después de la ocurrencia del evento que originó la incapacidad." |

Además del número de días, cambia el momento desde el que se cuenta el plazo: en un documento es la expedición por parte de la EPS y en el otro es la ocurrencia del evento.

**Impacto:** el chatbot podría responder cualquiera de los dos plazos, y un empleado podría presentar su incapacidad tarde.

**Qué necesitamos:** el plazo correcto y desde qué momento se cuenta. Con esa respuesta, corregir el documento que esté desactualizado.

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
| 8 | Los "Personal Practicante" solo aparecen en un contacto de *Auxilios*. Conviene confirmar si los practicantes son un tipo de personal aparte. | *Auxilios* |

Mientras Gestión Humana responde, **los documentos originales no se modifican**. El chatbot seguirá usando el texto tal como está.
