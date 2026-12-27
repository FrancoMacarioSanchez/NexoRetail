# Sesión: permisos por rol (2026-12-27)

Pedido por Franco: gerencia ve todo; ventas, presupuestos y clientes; caja, cobros; depósito, stock y envíos. Nadie más ve costos ni márgenes.

## Hecho
- `core/roles.py`: tabla de pantallas y acciones de Jarvis por rol, y middleware. Lo que no figura es solo de gerencia.
- Pantalla `Equipo` (`core/equipo.py`): gerencia suma personas, cambia rol y da de baja.
- Depósito recibe pedidos sin ver ni cambiar costos.
- Arreglo: el PDF del comprobante y el remito mostraban el costo como «Neto». Ahora es `Venta.neto_gravado`.

## Decisiones (inferidas, a confirmar)
- Usuario sin ficha de empleado: queda como vendedor. La cuenta principal (superusuario) es gerencia.
- El vendedor también convierte presupuestos en ventas.
- Cargar facturas de proveedor e ingreso de stock sin pedido es de gerencia, porque se escriben costos.

## Falta
- Definir con el contador cómo se discrimina el IVA del envío.
- APIServiceARCA hoy ignora el neto y el IVA que se le mandan y emite con el total.
- Desplegar: sin migraciones; alcanza con actualizar el código y reiniciar.

Tests: `DEBUG=1 python manage.py test` (163 OK).
