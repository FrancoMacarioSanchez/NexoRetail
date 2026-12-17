# Sesión: nuevo avatar de Jarvis (Blobatar)

- **Fecha**: 2026-12-17 · pedido de Franco · rama `Claude`. Sin deploy.

## Qué se hizo
- `static/jarvis/jarvis.js` es la versión nueva del widget (Vue 3 + `@blobatar/vue`, compilada en
  JarvisService/widget). Mismo contrato: `data-endpoint` recibe `mensaje` y responde HTML.
- `templates/partials/chat_message.html` ahora devuelve solo la burbuja de Jarvis (la del usuario la dibuja el widget).
- `chatbot_procesar_view` escapa el texto libre del modelo y el error antes de mandarlo como HTML.
- `base.html` pasa `data-csrf`.

## Qué falta
- Probarlo en Nexo Retail con Jarvis conectado (`JARVIS_URL` y `JARVIS_API_KEY` en el `.env`).
