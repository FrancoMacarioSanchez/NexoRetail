# Factura electrónica, anulación, importación y primeros pasos (2026-12-27)

## Qué se hizo
- **Factura electrónica** (`sales/arca.py`): se rehízo el pedido de CAE según el contrato de APIServiceARCA (antes no coincidía y todas fallaban). Valida la letra según emisor y receptor, manda el IVA por alícuota, guarda número, fecha y CAE. Si ARCA no responde, la venta queda «Sin CAE» y se reintenta con la misma referencia, sin duplicar.
- **Anular venta** (solo gerencia): emite la nota de crédito si había CAE, devuelve el stock, cancela el envío no entregado y libera el presupuesto. Si ARCA rechaza la nota, no se anula nada. Las anuladas no cuentan en informes, deudas ni métricas (`Venta.vigentes`).
- **Importar productos** (Inventario → Importar lista): Excel o CSV, alta y actualización de precios, con revisión antes de guardar.
- **Mi empresa** y **Primeros pasos**: datos que salen en los comprobantes y guía de puesta en marcha.
- **Comprobante** (`sales/comprobante.py`): PDF nuevo con los datos del corralón, QR y CAE. Antes salían los datos de una empresa de ejemplo («Nueva Casa S.A.») en todos.
- El CUIT del cliente admite guiones (antes el campo no alcanzaba y daba error).

## Al desplegar
1. APIServiceARCA primero (rama `Claude`), con `API_KEY_NEXORETAIL`.
2. En el `.env` de Nexo Retail: `ARCA_API_KEY` con esa misma clave.
3. `migrate_schemas` (agrega campos; no transforma datos).
4. Por cada corralón, cuando autorice a CoreX en ARCA: marcar `delegacion_aprobada` en el admin.

## Falta
- Probar con ARCA real (homologación y después una factura chica).
- Confirmar con el contador el IVA del envío: hoy se toma como 21 % incluido (`IVA_ENVIO`).
- Devolución parcial: hoy se anula la venta entera y se vuelve a vender.
