# Nexo Retail ⇄ Jarvis

**Jarvis** (servicio común en el VPS, repo `JarvisService`) interpreta lo que escribe o fotografía la persona: elige **una acción** y
completa sus parámetros. **Nexo calcula y ejecuta** con su propia base: áreas, materiales, precios y totales nunca los pone el modelo.
Cada consulta exitosa es 1 token del corralón (schema). Los botones y las confirmaciones no gastan tokens.

## Qué sabe hacer (`asistente/acciones.py`, catálogo `ACCIONES`)
| Tema | Acciones |
|---|---|
| Presupuestos | armar, corregir hablando, cambiar uno guardado, listar; con informe de obra si sale de un cálculo |
| Obra | superficies (rectángulo, L, triángulo, círculo…) y materiales por ambiente; abre el resultado en el previsualizador |
| Compras | qué reponer, pedido a proveedor, factura o remito por foto/PDF, recepción total o parcial, consulta |
| Stock y precios | buscar productos, cambiar precios o costos (con «deshacer») |
| Clientes y gestión | alta, ficha, deudas, resumen de ventas, envíos, ir a una pantalla |

## Cómo funciona
1. `POST /asistente/mensaje/` arma el contexto (`contexto.py`) y llama a la habilidad `asistente` de Jarvis.
2. `buscador.py` traduce lo que se dijo («hueco del 12») al producto del inventario. Lo dudoso queda marcado para revisar. Los nombres
   de proveedor que se confirman se recuerdan (`NombreAprendido`).
3. Lo que modifica datos queda como **borrador** (`borradores.py`): una tarjeta editable que no cambia nada hasta confirmar. Al confirmar
   se valida todo de nuevo. Hay un solo borrador abierto por usuario.
4. Los ingresos de stock pasan por `compras/servicios.py`, igual que las pantallas de Compras. Un comprobante ya cargado no entra dos veces.

Permisos: los mismos que el resto del sistema. Hoy Nexo no distingue roles, así que cualquier usuario del corralón puede usar todo.
Dictado: usa el reconocimiento de voz del navegador, que puede mandar el audio a su proveedor (Google en Chrome). El botón no aparece si
el navegador no lo soporta.

## Configuración
El chat aparece solo si hay `JARVIS_API_KEY`. En `/opt/corexit/retail/.env`:
```
JARVIS_URL=http://127.0.0.1:8006
JARVIS_API_KEY=<la clave "NexoRetail" de /etc/jarvis.env>
```
En `corexit-retail.service`, gunicorn necesita `--timeout 120` (por defecto corta a los 30 s y una factura grande tarda más).
Consumo: `GET /api/v1/jarvis/consumo/?tenant=<schema>` en Jarvis. La lectura de facturas de `/stock/ingreso/ia/` sigue igual, con el
buscador nuevo. El chat (`static/jarvis/jarvis.js`) se compila en `JarvisService/widget`: no editarlo acá.
