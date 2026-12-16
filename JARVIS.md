# Nexo Retail ⇄ Jarvis

El chatbot (`/chatbot/procesar/`) y la lectura de facturas (`/stock/ingreso/ia/`) le piden a **Jarvis** (servicio común en el VPS,
repo `JarvisService`) que interprete el texto/archivo; Nexo ejecuta el resultado con su base. Cada consulta exitosa es 1 token
del corralón (schema). El avatar es `static/jarvis/jarvis.js` y aparece solo si hay `JARVIS_API_KEY`.

`/opt/corexit/retail/.env`:
```
JARVIS_URL=http://127.0.0.1:8006
JARVIS_API_KEY=<la clave "NexoRetail" de /etc/jarvis.env>
```
Además, en `corexit-retail.service` agregar `--timeout 120` a gunicorn (por defecto corta a los 30 s y una factura grande tarda más).
Consumo: `GET /api/v1/jarvis/consumo/?tenant=<schema>` en Jarvis.
