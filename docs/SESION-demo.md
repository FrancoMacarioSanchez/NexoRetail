# Sesión: corralón de demostración (seed_demo)

Pedido de Franco (2026-12-18): una cuenta de demostración en cada sistema con métricas y movimientos
inventados; en Nexo Retail, además, stock completo.

## Qué se hizo
- `python manage.py seed_demo` crea el corralón demo en el schema `rtldemo`, dominio
  `rtldemo.<NEXO_TENANT_DOMAIN_BASE>` (en producción `rtldemo.corexit.tech`; se puede cambiar con `--dominio`).
- Carga: 114 materiales en 5 categorías y 14 subcategorías (ladrillos, cementos, áridos, hierros, cerámicos,
  pinturas, yeso, sanitarios, electricidad, gas, chapas, aberturas, herramientas, fijaciones) con datos del
  Previsualizador de obra; 6 proveedores, 18 clientes (RI, monotributo, exento y consumidor final),
  ~440 presupuestos en 90 días (~70 % convertidos en venta), envíos con 3 camiones y 3 choferes,
  cuenta corriente con saldos impagos, reposición semanal de stock, algunos productos en stock crítico
  y 4 solicitudes de la calculadora pública.
- Usuarios: `demo` (dueño, superusuario) y `vendedor`, `vendedora`, `caja`, `deposito`.
- Opciones: `--nueva-clave`, `--password`, `--rehacer`, `--borrar`, `--dias`.

## Decisiones
- La contraseña se genera al crear el demo y se muestra una sola vez en la consola; no queda en el repo.
- Solo toca el corralón marcado como demo (schema `rtldemo` + email `demo@corexit.tech`). Si ese schema
  fuera de un cliente real, el comando se niega.
- Las ventas son remitos internos (X): el demo no tiene delegación ARCA y nunca pide CAE.
- `COREX_SCHEMAS_DEMO = ['rtldemo']` en settings: `corex_push_metricas` no manda el demo al Hub.

## Qué falta
- Correrlo en el VPS (con orden de Franco) y que nginx/DNS atiendan `rtldemo.corexit.tech`.
