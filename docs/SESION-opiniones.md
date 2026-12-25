# Opiniones de los usuarios (2026-12-25)

Pedido de Franco: preguntar cada cierto tiempo, sin molestar, qué tan bien funciona la app y verlo en el Hub (Staff → Opiniones).
Diseño completo: `docs/SESION-opiniones.md` y `sdk/opiniones/LEEME.md` de CoreXit.

## Qué se hizo acá
- `corex_opiniones.py` y `opiniones.js`: copias del kit de CoreXit. **No editarlas acá**: se cambian en CoreXit y se copian.
- Quién opina: `opinante` en `customers/corex.py` (no la demo). El panel se carga en `templates/base.html`, más arriba que Jarvis.
- Sin tablas ni migraciones. Decide el Hub a quién le toca y cada cuánto.

## Qué falta
- Desplegar después del Hub. Necesita el token de ingesta (`COREX_HUB_INGEST_TOKEN`) en el `.env`; sin él, el panel no aparece.
