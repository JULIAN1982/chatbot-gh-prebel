# Librerías de terceros (copiadas en el proyecto)

Se guardan aquí, sin CDN, para que el chat web funcione on-premise sin salida a internet.

| Archivo | Librería | Versión | Licencia | Para qué |
|---|---|---|---|---|
| `marked.umd.js` | [marked](https://github.com/markedjs/marked) | 18.3.0 | MIT (`LICENSE-marked.txt`) | Convierte el Markdown de las respuestas en HTML |
| `purify.min.js` | [DOMPurify](https://github.com/cure53/DOMPurify) | 3.5.0 | Apache 2.0 / MPL 2.0 (`LICENSE-dompurify.txt`) | Limpia ese HTML antes de mostrarlo (evita que se ejecute código) |

Para actualizarlas, descarga la nueva versión desde `https://cdn.jsdelivr.net/npm/<paquete>@<versión>/...` y cambia la versión en esta tabla.
