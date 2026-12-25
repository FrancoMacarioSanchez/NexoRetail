# Jarvis: asistente completo en Nexo Retail (2026-12-25)

Pedido de Franco: que Jarvis procese compras de materiales, haga presupuestos y calcule áreas, «con funcionabilidad real».

## Qué se hizo
- App `asistente`: 19 acciones, borradores editables, buscador de productos y memoria de la charla. Reemplaza al chatbot viejo. Ver [JARVIS.md](../JARVIS.md).
- App `compras` (menú Inventario → Compras): pedidos, recepción total o parcial, comprobante por entrega, reposición según ventas de 30 días, copiar o mandar por WhatsApp.
- `sales/servicios.py`: cambio de precios compartido entre la pantalla y Jarvis.
- Previsualizador: abre las obras calculadas en el chat. Avisa antes de reemplazar un borrador.
- Detalle del presupuesto: el subtotal salía siempre en $0; corregido.
- Avisos de la esquina: subidos para que no los tape el botón de Jarvis.
- JarvisService: habilidad `asistente` de NexoRetail y chat nuevo (docs/SESION-asistente-nexo.md de ese repo).

## Decisiones (de Claude, a confirmar por Franco)
- El modelo interpreta y Nexo calcula. Nada se guarda sin confirmar.
- Un producto nuevo leído de una factura se crea con el margen habitual del corralón (la mediana) y se avisa para revisarlo.
- Un remito sin precios no toca los costos.
- Sin límites por rol, porque Nexo todavía no tiene roles.

## Pruebas
- 152 tests de Nexo y 30 de JarvisService en verde, ya con los cambios de seguridad de `Claude` integrados.
- Recorridos en navegador (compu, celular, oscuro) con un **modelo simulado**: falta probar la lectura con Gemini real.

## Falta
- `GEMINI_API_KEY` válida en `/etc/jarvis.env` (hoy da 401) y reiniciar `jarvis`.
- Merge a main y deploy con orden escrita de Franco: primero JarvisService; después Nexo, con `migrate_schemas` (`asistente.0001`, `compras.0001`) y `collectstatic`.
- Con la clave puesta, probar con facturas y remitos reales y ajustar.
