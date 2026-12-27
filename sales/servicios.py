"""Totales de un presupuesto (neto, costo, ganancia e IVA por alícuota), en un solo lugar."""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from productos.models import Producto

from . import arca
from .models import DetallePresupuesto, Envio, Venta

CENTAVO = Decimal('0.01')


def calcular_totales(lineas):
    """lineas = [(producto, cantidad, precio_unitario)] -> dict con los campos de totales de Presupuesto."""
    neto = costo = Decimal('0')
    iva = {}
    for producto, cantidad, precio in lineas:
        subtotal = cantidad * precio
        neto += subtotal
        costo += cantidad * producto.costo
        clave = str(producto.alicuota)
        iva[clave] = iva.get(clave, Decimal('0')) + subtotal * producto.alicuota / 100
    iva = {k: v.quantize(CENTAVO, ROUND_HALF_UP) for k, v in iva.items()}
    return {
        'costo_total': costo.quantize(CENTAVO, ROUND_HALF_UP),
        'ganancia_total': (neto - costo).quantize(CENTAVO, ROUND_HALF_UP),
        'iva_total_discriminado': {k: float(v) for k, v in iva.items()},  # JSONField: sin Decimal
        'total': (neto + sum(iva.values())).quantize(CENTAVO, ROUND_HALF_UP),
    }


def _aplicar(presupuesto, totales):
    for campo, valor in totales.items():
        setattr(presupuesto, campo, valor)
    presupuesto.save()


@transaction.atomic
def reemplazar_detalles(presupuesto, lineas):
    """Deja el presupuesto con estos renglones, al precio de hoy. lineas = [(producto, cantidad)]."""
    presupuesto.detalles.all().delete()
    DetallePresupuesto.objects.bulk_create(
        DetallePresupuesto(presupuesto=presupuesto, producto=p, cantidad=c, precio_unitario_historico=p.precio)
        for p, c in lineas)
    _aplicar(presupuesto, calcular_totales([(p, c, p.precio) for p, c in lineas]))
    return presupuesto


@transaction.atomic
def actualizar_precios(presupuesto):
    """Pasa los renglones al precio actual de cada producto y recalcula los totales."""
    lineas = []
    for d in presupuesto.detalles.select_related('producto'):
        d.precio_unitario_historico = d.producto.precio
        d.save(update_fields=['precio_unitario_historico'])
        lineas.append((d.producto, d.cantidad, d.producto.precio))
    _aplicar(presupuesto, calcular_totales(lineas))
    return presupuesto


class NoSePuedeAnular(Exception):
    pass


@transaction.atomic
def anular_venta(pk, usuario, motivo, empresa):
    """
    Anula una venta entera. Con CAE, primero sale la nota de crédito: si ARCA la rechaza no cambia nada.
    El presupuesto queda libre para volver a venderse.
    """
    venta = Venta.objects.select_for_update().get(pk=pk)
    if venta.anulada_el:
        raise NoSePuedeAnular('Ya estaba anulada.')
    if venta.arca_incierto:
        raise NoSePuedeAnular('No sabemos si ARCA llegó a emitir la factura. Reintentá la factura y después anulá.')
    if venta.cae:
        nota = arca.emitir_nota_credito(venta, empresa)
        venta.nc_cae, venta.nc_numero = nota['cae'], nota['numero']
        venta.nc_fecha, venta.nc_vencimiento_cae = nota['fecha'], nota['vencimiento']
    for d in venta.detalles.all():
        Producto.objects.filter(pk=d.producto_id).update(stock_actual=F('stock_actual') + d.cantidad)
    Envio.objects.filter(venta=venta).exclude(estado='E').update(estado='X')
    if venta.presupuesto_id:
        motivo = f'{motivo} (presupuesto N° {venta.presupuesto_id})'
    venta.presupuesto = None
    venta.anulada_el, venta.anulada_por, venta.motivo_anulacion = timezone.now(), usuario, motivo[:255]
    # Sin Venta.clean(): una regla nueva del medio de pago no puede impedir la anulación
    super(Venta, venta).save()
    return venta
