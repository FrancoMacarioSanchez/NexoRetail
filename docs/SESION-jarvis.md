# Sesión: Jarvis (asistente común) en Nexo Retail

Fecha: 2026-12-16.

## Qué se hizo
- Nuevo servicio **Jarvis** (repo `JarvisService`, puerto 8006 en el VPS): interpreta texto/archivos con Gemini y mide el consumo.
  Un token = una interacción exitosa. Ver `JARVIS.md`.
- Nexo Retail: el chatbot y la lectura de facturas llaman a Jarvis (`core/jarvis.py`) en vez de a Gemini; avatar animado
  flotante (`static/jarvis/jarvis.js`); HTML del chat escapado; se sacaron las dependencias de Google.
- Se eliminó todo lo de **Aidy** (la app ya no existía en el código; se borró la rama `aidy`).
- Esta rama incluye el trabajo del Hub (`corex_agent`) y de obras (`construccion`, `informes`) que estaba en `aidy`.

## Decisiones
- Conflicto de `NexoRetail/settings.py` con `main` (lista de apps compartidas/por tenant y URLs de login): se mantuvo la versión de
  la línea Hub/obras. Diferencia a revisar al aprobar: `django.contrib.staticfiles` quedó en `SHARED_APPS`.
- Cada consulta con error o respuesta inválida cuesta 0 tokens; hay un tope diario por corralón (`JARVIS_LIMITE_DIARIO`, 500).

## Qué falta
- Desplegar Jarvis en el VPS (`deploy/instalar.sh` del repo JarvisService), DNS opcional, y en Nexo `JARVIS_URL`, `JARVIS_API_KEY`
  y `--timeout 120` en gunicorn (ver `JARVIS.md`).
- Aprobar el merge de `Claude` a `main`.
