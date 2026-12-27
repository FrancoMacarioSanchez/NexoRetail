"""Reglas de las compras. Las usan las pantallas y Jarvis: todo lo que mueve stock o costos pasa por acá."""
from datetime import timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from statistics import median

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from productos.models import Producto

from .models import Compra, DetalleCompra

CENTAVO = Decimal('0.01')
UNIDAD_CORTA = {'UN': 'un.', 'KG': 'kg', 'M': 'm', 'M2': 'm²', 'M3': 'm³', 'L': 'l', 'PACK': 'pack', 'BOL': 'bolsas', 'PAL': 'pallets'}
DIAS_VENTAS = 30       # ventana para medir el ritmo de venta
DIAS_COBERTURA = 21    # cuántos días de venta cubre el pedido sugerido


class ErrorCompra(ValueError):
    """El texto se le muestra a la persona."""


def _decimal(valor, campo):
    try:
        n = Decimal(str(valor).replace(',', '.'))
    except (ArithmeticError, ValueError):
        raise ErrorCompra(f'{campo}: «{valor}» no es un número.') from None
    if not n.is_finite() or n < 0 or n >= Decimal('10000000000'):
        raise ErrorCompra(f'{campo}: «{valor}» no es un valor válido.')
    return n.quantize(CENTAVO, ROUND_HALF_UP)


def _lineas(lineas):
    """[{producto_id, cantidad, costo}] -> {producto_id: [cantidad, costo]} (junta renglones repetidos)."""
    salida = {}
    for linea in lineas:
        cantidad = _decimal(linea.get('cantidad'), 'Cantidad')
        costo = _decimal(linea.get('costo') or 0, 'Costo')
        if cantidad <= 0:
            continue
        pid = int(linea['producto_id'])
        if pid in salida:
            salida[pid][0] += cantidad
            salida[pid][1] = costo or salida[pid][1]
        else:
            salida[pid] = [cantidad, costo]
    if not salida:
        raise ErrorCompra('La compra no tiene productos.')
    return salida


@transaction.atomic
def crear_compra(proveedor, lineas, usuario=None, fecha_esperada=None, comprobante='', notas='', fecha=None):
    """Registra un pedido a un proveedor. No toca el stock: eso pasa al recibirla."""
    lineas = _lineas(lineas)
    productos = Producto.objects.in_bulk(lineas)
    if len(productos) != len(lineas):
        raise ErrorCompra('Uno de los productos ya no existe. Armá la compra de nuevo.')
    compra = Compra.objects.create(
        proveedor=proveedor, proveedor_nombre=proveedor.nombre if proveedor else '', creada_por=usuario,
        fecha=fecha or timezone.localdate(), fecha_esperada=fecha_esperada, comprobante=comprobante[:60], notas=notas,
    )
    DetalleCompra.objects.bulk_create(
        DetalleCompra(compra=compra, producto=productos[pid], cantidad=cantidad, costo_unitario=costo or productos[pid].costo)
        for pid, (cantidad, costo) in lineas.items())
    return compra


def precio_con_margen(producto, costo_nuevo):
    """Precio de venta que mantiene el margen que el producto tenía con su costo anterior."""
    if not producto.costo or producto.costo <= 0 or not producto.precio:
        return producto.precio
    return (producto.precio * costo_nuevo / producto.costo).quantize(CENTAVO, ROUND_HALF_UP)


@transaction.atomic
def recibir(compra, lineas, comprobante='', mantener_margen=False, version=None):
    """Suma al stock lo que llegó y actualiza el costo.

    lineas = [{producto_id, cantidad, costo}] con lo recibido AHORA. Si vino algo que no estaba en el pedido, se agrega.
    Con mantener_margen, si cambió el costo también se ajusta el precio de venta.
    `version` es la que tenía la pantalla (Compra.version): si otro ya guardó una recepción, no se suma dos veces.
    """
    compra = Compra.objects.select_for_update().get(pk=compra.pk)
    if version is not None and version != compra.version:
        raise ErrorCompra(f'La compra #{compra.pk} cambió mientras la mirabas. Revisá lo que ya se recibió y volvé a cargar.')
    if not compra.pendiente:
        raise ErrorCompra(f'La compra #{compra.pk} ya está {compra.get_estado_display().lower()}.')
    lineas = _lineas(lineas)
    # Siempre en el mismo orden, para que dos recepciones a la vez no se traben entre sí.
    productos = {p.pk: p for p in Producto.objects.select_for_update().filter(pk__in=lineas).order_by('pk')}
    if len(productos) != len(lineas):
        raise ErrorCompra('Uno de los productos ya no existe. Revisá la compra.')

    detalles = {d.producto_id: d for d in compra.detalles.all()}
    for pid, (cantidad, costo) in lineas.items():
        producto, detalle = productos[pid], detalles.get(pid)
        if detalle is None:
            detalle = DetalleCompra(compra=compra, producto=producto, cantidad=cantidad)
        detalle.cantidad_recibida += cantidad
        detalle.cantidad = max(detalle.cantidad, detalle.cantidad_recibida)
        detalle.costo_unitario = costo or detalle.costo_unitario or producto.costo
        detalle.save()

        producto.stock_actual += cantidad
        campos = ['stock_actual']
        nuevo = detalle.costo_unitario
        if nuevo > 0 and nuevo != producto.costo:
            if mantener_margen:
                producto.precio = precio_con_margen(producto, nuevo)
                campos.append('precio')
            producto.costo = nuevo
            campos.append('costo')
        producto.save(update_fields=campos)
        if compra.proveedor_id:
            producto.proveedores.add(compra.proveedor_id)

    completa = not compra.detalles.filter(cantidad_recibida__lt=F('cantidad')).exists()
    compra.estado = Compra.RECIBIDA if completa else Compra.PARCIAL
    compra.recibida_el = timezone.now()
    compra.sumar_comprobante(comprobante)
    compra.save()
    return compra


@transaction.atomic
def cancelar(compra):
    """Cancela lo que falta llegar. Lo que ya se recibió queda en el stock."""
    compra = Compra.objects.select_for_update().get(pk=compra.pk)
    if not compra.pendiente:
        raise ErrorCompra(f'La compra #{compra.pk} ya está {compra.get_estado_display().lower()}.')
    # Si ya había llegado una parte, el pedido se cierra con lo recibido.
    compra.estado = Compra.RECIBIDA if compra.estado == Compra.PARCIAL else Compra.CANCELADA
    compra.save(update_fields=['estado'])
    return compra


def compra_repetida(proveedor, comprobante):
    """Compra ya cargada con el mismo número de factura o remito (evita sumar el stock dos veces)."""
    comprobante = (comprobante or '').strip()
    if not comprobante:
        return None
    parecidas = Compra.objects.filter(comprobante__icontains=comprobante, proveedor=proveedor).exclude(estado=Compra.CANCELADA)
    return next((c for c in parecidas if comprobante.lower() in [x.lower() for x in c.comprobantes]), None)


def margen_habitual():
    """Relación precio/costo más común del corralón: sirve para proponer el precio de un producto nuevo."""
    relaciones = [float(p) / float(c) for p, c in
                  Producto.objects.filter(costo__gt=0, precio__gt=0).values_list('precio', 'costo')[:5000]]
    return Decimal(str(round(median(relaciones), 4))) if relaciones else Decimal('1.40')


def _en_camino():
    filas = (DetalleCompra.objects.filter(compra__estado__in=Compra.PENDIENTES)
             .values('producto').annotate(n=Sum(F('cantidad') - F('cantidad_recibida'))))
    return {f['producto']: f['n'] for f in filas}


def sugerir_reposicion(proveedor=None):
    """Qué conviene comprar: lo que está en stock crítico, descontando lo que ya viene en camino.

    La cantidad cubre DIAS_COBERTURA días al ritmo de venta del último mes y, como mínimo, deja el doble del
    stock crítico. Devuelve [{proveedor, items: [{producto, cantidad, costo, vendido, en_camino}], total}].
    """
    from sales.models import DetalleVenta

    desde = timezone.now() - timedelta(days=DIAS_VENTAS)
    vendidos = {f['producto']: f['n'] for f in DetalleVenta.objects.filter(venta__anulada_el__isnull=True, venta__fecha__gte=desde)
                .values('producto').annotate(n=Sum('cantidad'))}
    en_camino = _en_camino()
    # Proveedor de cada producto: el de la última compra; si nunca se compró, el primero que tenga asignado.
    ultimo = {}
    for pid, prov in (DetalleCompra.objects.filter(compra__proveedor__isnull=False)
                      .order_by('compra_id').values_list('producto_id', 'compra__proveedor_id')):
        ultimo[pid] = prov

    productos = (Producto.objects.filter(stock_critico__gt=0, stock_actual__lte=F('stock_critico'))
                 .prefetch_related('proveedores').order_by('nombre'))
    grupos = {}
    for p in productos:
        viene = en_camino.get(p.pk) or Decimal(0)
        vendido = vendidos.get(p.pk) or Decimal(0)
        objetivo = max(vendido / DIAS_VENTAS * DIAS_COBERTURA, p.stock_critico * 2)
        cantidad = objetivo - max(p.stock_actual, Decimal(0)) - viene
        if cantidad <= 0:
            continue
        cantidad = cantidad.quantize(Decimal(1), ROUND_CEILING)
        proveedores = {x.pk: x for x in p.proveedores.all()}
        elegido = proveedores.get(ultimo.get(p.pk)) or next(iter(proveedores.values()), None)
        if proveedor and proveedor.pk not in proveedores:
            continue
        elegido = proveedor or elegido
        grupo = grupos.setdefault(elegido.pk if elegido else 0, {'proveedor': elegido, 'items': [], 'total': Decimal(0)})
        grupo['items'].append({'producto': p, 'cantidad': cantidad, 'costo': p.costo, 'vendido': vendido, 'en_camino': viene})
        grupo['total'] += cantidad * p.costo
    return sorted(grupos.values(), key=lambda g: (g['proveedor'] is None, -g['total']))


def texto_pedido(compra, comercio=''):
    """Pedido en texto plano, para mandar por WhatsApp o mail (sin costos)."""
    lineas = [f'Hola, soy de {comercio}.' if comercio else 'Hola.', f'Te paso el pedido #{compra.pk}:']
    for d in compra.detalles.select_related('producto'):
        cantidad = f'{d.cantidad:f}'.rstrip('0').rstrip('.')
        codigo = f' ({d.producto.sku})' if d.producto.sku else ''
        lineas.append(f'- {cantidad} {UNIDAD_CORTA[d.producto.unidad_medida]} · {d.producto.nombre}{codigo}')
    if compra.fecha_esperada:
        lineas.append(f'Lo necesitamos para el {compra.fecha_esperada:%d/%m/%Y}.')
    if compra.notas:
        lineas.append(compra.notas)
    lineas.append('¿Me confirmás precio y entrega? Gracias.')
    return '\n'.join(lineas)
