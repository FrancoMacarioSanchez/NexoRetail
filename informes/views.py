"""
Informes de gestión: ventas, productos, clientes, inventario, presupuestos,
logística, equipo y solicitudes de obra, filtrables por período y
exportables a CSV.
"""

import csv
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Q, Sum
from django.db.models.functions import ExtractHour, ExtractWeekDay, TruncDay, TruncMonth
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from construccion.models import SolicitudObra
from productos.models import Producto
from sales.models import DetalleVenta, Envio, Presupuesto, Venta


SECCIONES = [
    ('resumen', 'Resumen'),
    ('ventas', 'Ventas'),
    ('productos', 'Productos'),
    ('clientes', 'Clientes'),
    ('inventario', 'Inventario'),
    ('presupuestos', 'Presupuestos'),
    ('logistica', 'Logística'),
    ('equipo', 'Equipo'),
    ('obra', 'Solicitudes de obra'),
]

PERIODOS = [
    ('hoy', 'Hoy'),
    ('7d', '7 días'),
    ('30d', '30 días'),
    ('mes', 'Este mes'),
    ('mes_anterior', 'Mes anterior'),
    ('anio', 'Este año'),
]

DIAS = ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb']  # ExtractWeekDay: 1 = domingo
MONEDA = DecimalField(max_digits=16, decimal_places=2)


# =====================================================================
# Utilidades
# =====================================================================

def _d(v):
    return Decimal(v or 0)


def _f(v):
    return float(v or 0)


def _pct(actual, anterior):
    actual, anterior = _f(actual), _f(anterior)
    if not anterior:
        return None
    return round((actual - anterior) / abs(anterior) * 100, 1)


def _fecha(txt):
    try:
        return date.fromisoformat(txt)
    except (TypeError, ValueError):
        return None


def rango_desde_request(request, hoy=None):
    """Devuelve (desde, hasta, clave_periodo) con fechas inclusivas."""
    hoy = hoy or timezone.localdate()
    p = request.GET.get('p', '30d')
    desde, hasta = _fecha(request.GET.get('desde')), _fecha(request.GET.get('hasta'))
    if p == 'custom' and desde and hasta:
        if desde > hasta:
            desde, hasta = hasta, desde
        return desde, hasta, 'custom'
    if p == 'hoy':
        return hoy, hoy, p
    if p == '7d':
        return hoy - timedelta(days=6), hoy, p
    if p == 'mes':
        return hoy.replace(day=1), hoy, p
    if p == 'mes_anterior':
        fin = hoy.replace(day=1) - timedelta(days=1)
        return fin.replace(day=1), fin, p
    if p == 'anio':
        return hoy.replace(month=1, day=1), hoy, p
    return hoy - timedelta(days=29), hoy, '30d'


def periodo_anterior(desde, hasta):
    dias = (hasta - desde).days + 1
    return desde - timedelta(days=dias), desde - timedelta(days=1)


def _ventas(desde, hasta):
    return Venta.vigentes.filter(fecha__date__gte=desde, fecha__date__lte=hasta)


def _iva(qs):
    total = Decimal('0')
    for d in qs.values_list('iva_total_discriminado', flat=True):
        if isinstance(d, dict):
            for v in d.values():
                try:
                    total += Decimal(str(v))
                except Exception:
                    pass
    return total


def _kpis_ventas(qs):
    a = qs.aggregate(total=Sum('totales'), n=Count('id'), ganancia=Sum('ganancia_total'),
                     costo=Sum('costo_total'), envio=Sum('costo_envio'))
    total, n = _d(a['total']), a['n'] or 0
    margen = round(_f(a['ganancia']) / _f(total) * 100, 1) if total else None
    return {
        'margen_txt': f"margen {str(margen).replace('.', ',')}%" if margen is not None else '',
        'total': total,
        'n': n,
        'ticket': (total / n) if n else Decimal('0'),
        'ganancia': _d(a['ganancia']),
        'costo': _d(a['costo']),
        'envio': _d(a['envio']),
        'margen': margen,
        'iva': _iva(qs),
    }


def serie_diaria(qs, desde, hasta):
    """Serie de facturación y ganancia; agrupa por mes si el rango es largo."""
    por_mes = (hasta - desde).days > 120
    trunc = TruncMonth('fecha') if por_mes else TruncDay('fecha')
    filas = qs.annotate(t=trunc).values('t').annotate(total=Sum('totales'), ganancia=Sum('ganancia_total'), n=Count('id'))
    datos = {}
    for f in filas:
        clave = f['t'].date() if hasattr(f['t'], 'date') else f['t']
        if por_mes:
            clave = clave.replace(day=1)
        datos[clave] = f

    etiquetas, totales, ganancias, cantidades = [], [], [], []
    cursor = desde.replace(day=1) if por_mes else desde
    while cursor <= hasta:
        f = datos.get(cursor, {})
        etiquetas.append(cursor.strftime('%m/%Y') if por_mes else cursor.strftime('%d/%m'))
        totales.append(_f(f.get('total')))
        ganancias.append(_f(f.get('ganancia')))
        cantidades.append(f.get('n', 0))
        if por_mes:
            cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        else:
            cursor += timedelta(days=1)
    return {'labels': etiquetas, 'total': totales, 'ganancia': ganancias, 'n': cantidades, 'por_mes': por_mes}


def _detalle_productos(desde, hasta):
    subtotal = ExpressionWrapper(F('cantidad') * F('precio_unitario_historico'), output_field=MONEDA)
    costo = ExpressionWrapper(F('cantidad') * F('producto__costo'), output_field=MONEDA)
    return (
        DetalleVenta.objects
        .filter(venta__anulada_el__isnull=True, venta__fecha__date__gte=desde, venta__fecha__date__lte=hasta)
        .values('producto_id', 'producto__nombre', 'producto__sku', 'producto__categoria__nombre', 'producto__unidad_medida')
        .annotate(cant=Sum('cantidad'), facturado=Sum(subtotal), costo_total=Sum(costo), ventas=Count('venta', distinct=True))
    )


def _tabla_productos(desde, hasta, limite=None):
    filas = []
    for r in _detalle_productos(desde, hasta).order_by('-facturado'):
        fact, cost = _d(r['facturado']), _d(r['costo_total'])
        filas.append({
            'id': r['producto_id'], 'nombre': r['producto__nombre'], 'sku': r['producto__sku'] or '',
            'categoria': r['producto__categoria__nombre'] or 'Sin categoría', 'unidad': r['producto__unidad_medida'],
            'cantidad': _d(r['cant']), 'facturado': fact, 'ganancia': fact - cost,
            'margen': round(_f(fact - cost) / _f(fact) * 100, 1) if fact else None, 'ventas': r['ventas'],
        })
    return filas[:limite] if limite else filas


def _tabla_clientes(desde, hasta):
    filas = []
    qs = (_ventas(desde, hasta)
          .values('cliente_id', 'cliente__nombre', 'cliente__apellido', 'cliente__cuit')
          .annotate(n=Count('id'), total=Sum('totales'), ganancia=Sum('ganancia_total'), ultima=Max('fecha'),
                    deuda=Sum('totales', filter=Q(estado_pago='IMPAGA')))
          .order_by('-total'))
    for r in qs:
        nombre = ' '.join(x for x in [r['cliente__nombre'], r['cliente__apellido']] if x) or 'Consumidor final / mostrador'
        filas.append({'id': r['cliente_id'], 'nombre': nombre, 'cuit': r['cliente__cuit'] or '', 'n': r['n'],
                      'total': _d(r['total']), 'ganancia': _d(r['ganancia']), 'ultima': r['ultima'],
                      'deuda': _d(r['deuda']), 'ticket': _d(r['total']) / r['n'] if r['n'] else 0})
    return filas


# =====================================================================
# Secciones
# =====================================================================

def seccion_resumen(desde, hasta):
    qs = _ventas(desde, hasta)
    a_desde, a_hasta = periodo_anterior(desde, hasta)
    k, ka = _kpis_ventas(qs), _kpis_ventas(_ventas(a_desde, a_hasta))

    medios = [{'nombre': r['medio_pago__nombre'] or 'Sin medio', 'total': _f(r['total']), 'n': r['n']}
              for r in qs.values('medio_pago__nombre').annotate(total=Sum('totales'), n=Count('id')).order_by('-total')]
    comprobantes = [{'nombre': dict(Venta.TIPO_FACTURA_CHOICES).get(r['tipo_factura'], r['tipo_factura']),
                     'total': _f(r['total']), 'n': r['n']}
                    for r in qs.values('tipo_factura').annotate(total=Sum('totales'), n=Count('id')).order_by('-total')]

    impagas = Venta.vigentes.filter(estado_pago='IMPAGA').aggregate(t=Sum('totales'), n=Count('id'))
    pres = Presupuesto.objects.filter(fecha_creacion__date__gte=desde, fecha_creacion__date__lte=hasta)
    pres_n = pres.count()
    pres_conv = pres.filter(venta_asociada__isnull=False).count()
    stock_critico = Producto.objects.filter(stock_actual__lte=F('stock_critico')).count()

    return {
        'k': k, 'ka': ka,
        'deltas': {c: _pct(k[c], ka[c]) for c in ('total', 'n', 'ticket', 'ganancia')},
        'serie': serie_diaria(qs, desde, hasta),
        'medios': medios,
        'comprobantes': comprobantes,
        'impagas_total': _d(impagas['t']), 'impagas_n': impagas['n'] or 0,
        'pres_n': pres_n, 'pres_conv': pres_conv,
        'pres_tasa': round(pres_conv / pres_n * 100, 1) if pres_n else None,
        'stock_critico': stock_critico,
        'top_productos': _tabla_productos(desde, hasta, 5),
        'top_clientes': _tabla_clientes(desde, hasta)[:5],
        'solicitudes_nuevas': SolicitudObra.objects.filter(estado='NUEVA').count(),
    }


def seccion_ventas(desde, hasta):
    qs = _ventas(desde, hasta).select_related('cliente', 'vendedor', 'medio_pago').order_by('-fecha')
    por_dia = {r['d']: _f(r['t']) for r in qs.annotate(d=ExtractWeekDay('fecha')).values('d').annotate(t=Sum('totales'))}
    por_hora = {r['h']: r['n'] for r in qs.annotate(h=ExtractHour('fecha')).values('h').annotate(n=Count('id'))}
    estados = [{'nombre': dict(Venta.ESTADO_PAGO_CHOICES).get(r['estado_pago'], r['estado_pago']), 'total': _f(r['t']), 'n': r['n']}
               for r in qs.values('estado_pago').annotate(t=Sum('totales'), n=Count('id'))]
    return {
        'k': _kpis_ventas(qs),
        'ventas': qs[:300],
        'cantidad_total': qs.count(),
        'semana': {'labels': [DIAS[i % 7] for i in range(1, 8)], 'data': [por_dia.get(i % 7 + 1, 0) for i in range(1, 8)]},
        'horas': {'labels': [f'{h}h' for h in range(6, 23)], 'data': [por_hora.get(h, 0) for h in range(6, 23)]},
        'estados': estados,
    }


def seccion_productos(desde, hasta):
    filas = _tabla_productos(desde, hasta)
    por_cat = defaultdict(lambda: Decimal('0'))
    for f in filas:
        por_cat[f['categoria']] += f['facturado']
    vendidos = {f['id'] for f in filas}
    sin_movimiento = (Producto.objects.exclude(id__in=vendidos).filter(stock_actual__gt=0)
                      .annotate(valor=ExpressionWrapper(F('stock_actual') * F('costo'), output_field=MONEDA))
                      .order_by('-valor')[:25])
    categorias = sorted(por_cat.items(), key=lambda x: -x[1])
    return {
        'filas': filas,
        'categorias': [{'nombre': n, 'total': _f(t)} for n, t in categorias],
        'sin_movimiento': sin_movimiento,
        'facturado': sum((f['facturado'] for f in filas), Decimal('0')),
        'ganancia': sum((f['ganancia'] for f in filas), Decimal('0')),
    }


def seccion_clientes(desde, hasta):
    filas = _tabla_clientes(desde, hasta)
    deudores = (Venta.vigentes.filter(estado_pago='IMPAGA')
                .values('cliente_id', 'cliente__nombre', 'cliente__apellido')
                .annotate(deuda=Sum('totales'), n=Count('id'), desde=Max('fecha')).order_by('-deuda')[:20])
    return {
        'filas': filas,
        'deudores': [{**d, 'nombre': ' '.join(x for x in [d['cliente__nombre'], d['cliente__apellido']] if x) or 'Sin cliente'} for d in deudores],
        'activos': len([f for f in filas if f['id']]),
    }


def seccion_inventario():
    valor_costo = ExpressionWrapper(F('stock_actual') * F('costo'), output_field=MONEDA)
    valor_venta = ExpressionWrapper(F('stock_actual') * F('precio'), output_field=MONEDA)
    tot = Producto.objects.aggregate(costo=Sum(valor_costo), venta=Sum(valor_venta), n=Count('id'))
    por_cat = (Producto.objects.values('categoria__nombre')
               .annotate(n=Count('id'), costo=Sum(valor_costo), venta=Sum(valor_venta),
                         criticos=Count('id', filter=Q(stock_actual__lte=F('stock_critico'))))
               .order_by('-costo'))
    criticos = (Producto.objects.filter(stock_actual__lte=F('stock_critico'))
                .annotate(faltante=ExpressionWrapper(F('stock_critico') - F('stock_actual'), output_field=MONEDA))
                .select_related('categoria').order_by('stock_actual')[:50])
    sin_stock = Producto.objects.filter(stock_actual__lte=0).count()

    # Productos de obra a los que les falta algún dato para el previsualizador
    incompletos = []
    for p in Producto.objects.exclude(rol_construccion='').order_by('rol_construccion', 'nombre'):
        falta = None
        if p.rol_construccion == 'LADRILLO' and not (p.largo_cm and p.ancho_cm and p.alto_cm):
            falta = 'medidas (largo, ancho y alto)'
        elif p.rol_construccion in ('CEMENTO', 'CAL') and not p.contenido_por_unidad and p.unidad_medida != 'KG':
            falta = 'kg por bolsa'
        elif p.rol_construccion in ('ARENA', 'PIEDRA') and not p.contenido_por_unidad and p.unidad_medida != 'M3':
            falta = 'm³ por unidad'
        elif p.rol_construccion == 'HIERRO' and not (p.peso_kg or p.contenido_por_unidad) and p.unidad_medida != 'KG':
            falta = 'peso por barra'
        elif p.rol_construccion in ('CERAMICO', 'ADHESIVO', 'PASTINA', 'PINTURA') and not p.rendimiento_m2 \
                and not (p.rol_construccion == 'CERAMICO' and p.unidad_medida == 'M2'):
            falta = 'rendimiento (m² por unidad)'
        if falta:
            incompletos.append({'p': p, 'falta': falta})

    return {
        'valor_costo': _d(tot['costo']), 'valor_venta': _d(tot['venta']),
        'margen_potencial': _d(tot['venta']) - _d(tot['costo']),
        'n': tot['n'] or 0, 'sin_stock': sin_stock,
        'por_categoria': [{**r, 'nombre': r['categoria__nombre'] or 'Sin categoría', 'costo': _d(r['costo']), 'venta': _d(r['venta'])} for r in por_cat],
        'criticos': criticos, 'incompletos': incompletos,
    }


def seccion_presupuestos(desde, hasta):
    qs = Presupuesto.objects.filter(fecha_creacion__date__gte=desde, fecha_creacion__date__lte=hasta)
    n, conv = qs.count(), qs.filter(venta_asociada__isnull=False)
    a = qs.aggregate(total=Sum('total'))
    pendientes = qs.filter(venta_asociada__isnull=True).select_related('cliente', 'presupuestante').order_by('-total')[:50]
    por_usuario = (qs.values('presupuestante__username', 'presupuestante__first_name', 'presupuestante__last_name')
                   .annotate(n=Count('id'), total=Sum('total'), convertidos=Count('id', filter=Q(venta_asociada__isnull=False)))
                   .order_by('-total'))
    return {
        'n': n, 'total': _d(a['total']), 'convertidos': conv.count(),
        'monto_convertido': _d(conv.aggregate(t=Sum('total'))['t']),
        'tasa': round(conv.count() / n * 100, 1) if n else None,
        'pendientes': pendientes,
        'por_usuario': [{**u, 'nombre': (f"{u['presupuestante__first_name'] or ''} {u['presupuestante__last_name'] or ''}".strip()
                                         or u['presupuestante__username'] or 'Sin usuario'),
                         'tasa': round(u['convertidos'] / u['n'] * 100, 1) if u['n'] else None} for u in por_usuario],
    }


def seccion_logistica(desde, hasta):
    qs = Envio.objects.filter(fecha_programada__gte=desde, fecha_programada__lte=hasta)
    estados = dict(Envio.ESTADO_CHOICES)
    por_estado = [{'clave': r['estado'], 'nombre': estados.get(r['estado'], r['estado']), 'n': r['n']}
                  for r in qs.values('estado').annotate(n=Count('id')).order_by('estado')]
    por_chofer = (qs.values('chofer__nombre', 'chofer__apellido')
                  .annotate(n=Count('id'), entregados=Count('id', filter=Q(estado='E'))).order_by('-n'))
    por_vehiculo = qs.values('vehiculo__patente', 'vehiculo__modelo').annotate(n=Count('id')).order_by('-n')
    proximos = (Envio.objects.filter(estado__in=['P', 'A', 'C'], fecha_programada__gte=timezone.localdate())
                .select_related('venta', 'chofer', 'vehiculo').order_by('fecha_programada')[:30])
    atrasados = Envio.objects.filter(estado__in=['P', 'A', 'C'], fecha_programada__lt=timezone.localdate()).count()
    n = qs.count()
    entregados = qs.filter(estado='E').count()
    return {
        'n': n, 'entregados': entregados, 'atrasados': atrasados,
        'tasa': round(entregados / n * 100, 1) if n else None,
        'por_estado': por_estado,
        'por_chofer': [{**c, 'nombre': f"{c['chofer__nombre'] or ''} {c['chofer__apellido'] or ''}".strip() or 'Sin asignar'} for c in por_chofer],
        'por_vehiculo': [{**v, 'nombre': v['vehiculo__patente'] or 'Sin asignar'} for v in por_vehiculo],
        'proximos': proximos,
        'facturado_envios': _d(_ventas(desde, hasta).aggregate(t=Sum('costo_envio'))['t']),
    }


def seccion_equipo(desde, hasta):
    filas = []
    for r in (_ventas(desde, hasta).values('vendedor__username', 'vendedor__first_name', 'vendedor__last_name')
              .annotate(n=Count('id'), total=Sum('totales'), ganancia=Sum('ganancia_total')).order_by('-total')):
        nombre = f"{r['vendedor__first_name'] or ''} {r['vendedor__last_name'] or ''}".strip() or r['vendedor__username'] or 'Sin vendedor'
        total = _d(r['total'])
        filas.append({'nombre': nombre, 'n': r['n'], 'total': total, 'ganancia': _d(r['ganancia']),
                      'ticket': total / r['n'] if r['n'] else 0})
    return {'filas': filas}


def seccion_obra(desde, hasta):
    qs = SolicitudObra.objects.filter(creada__date__gte=desde, creada__date__lte=hasta)
    estados = dict(SolicitudObra.ESTADO_CHOICES)
    por_estado = [{'nombre': estados.get(r['estado'], r['estado']), 'n': r['n']}
                  for r in qs.values('estado').annotate(n=Count('id'))]
    materiales = defaultdict(lambda: {'unidades': 0.0, 'solicitudes': 0, 'unidad': ''})
    tipos = defaultdict(int)
    for s in qs:
        for m in s.materiales or []:
            item = materiales[m.get('nombre') or '¿?']
            item['unidades'] += float(m.get('unidades') or 0)
            item['solicitudes'] += 1
            item['unidad'] = m.get('unidad_venta') or ''
        for e in (s.proyecto or {}).get('elementos', []):
            tipos[e.get('tipo', '')] += 1
    n = qs.count()
    presupuestadas = qs.filter(estado='PRESUPUESTADA').count()
    nombres_tipo = {'MURO': 'Muros', 'REVOQUE': 'Revoques', 'CONTRAPISO': 'Contrapisos',
                    'HORMIGON': 'Losas / hormigón', 'PISO': 'Pisos', 'PINTURA': 'Pintura'}
    return {
        'n': n, 'presupuestadas': presupuestadas,
        'tasa': round(presupuestadas / n * 100, 1) if n else None,
        'por_estado': por_estado,
        'materiales': sorted(({'nombre': k, **v} for k, v in materiales.items()), key=lambda x: -x['solicitudes'])[:20],
        'tipos': [{'nombre': nombres_tipo.get(k, k), 'n': v} for k, v in sorted(tipos.items(), key=lambda x: -x[1])],
        'ultimas': qs[:10],
    }


# =====================================================================
# Exportación CSV
# =====================================================================

def _csv(nombre, encabezados, filas):
    resp = HttpResponse(content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = f'attachment; filename="{nombre}.csv"'
    resp.write('﻿')  # BOM para que Excel respete los acentos
    w = csv.writer(resp, delimiter=';')
    w.writerow(encabezados)
    for f in filas:
        w.writerow([str(x).replace('.', ',') if isinstance(x, (Decimal, float)) else x for x in f])
    return resp


def exportar(tabla, desde, hasta):
    sufijo = f'{desde:%Y%m%d}-{hasta:%Y%m%d}'
    if tabla == 'ventas':
        qs = _ventas(desde, hasta).select_related('cliente', 'vendedor', 'medio_pago').order_by('-fecha')
        return _csv(f'ventas_{sufijo}', ['Fecha', 'Comprobante', 'Número', 'Cliente', 'Receptor', 'Vendedor', 'Medio de pago', 'Estado', 'Envío', 'Ganancia', 'Total'],
                    [[timezone.localtime(v.fecha).strftime('%d/%m/%Y %H:%M'), v.get_tipo_factura_display(), f'{v.punto_venta}-{v.id:08d}',
                      str(v.cliente or ''), v.receptor, v.vendedor.username if v.vendedor else '', v.medio_pago.nombre,
                      v.get_estado_pago_display(), v.costo_envio, v.ganancia_total, v.totales] for v in qs])
    if tabla == 'productos':
        return _csv(f'productos_vendidos_{sufijo}', ['Producto', 'SKU', 'Categoría', 'Cantidad', 'Unidad', 'Ventas', 'Facturado', 'Ganancia estimada', 'Margen %'],
                    [[f['nombre'], f['sku'], f['categoria'], f['cantidad'], f['unidad'], f['ventas'], f['facturado'], f['ganancia'], f['margen'] or ''] for f in _tabla_productos(desde, hasta)])
    if tabla == 'clientes':
        return _csv(f'clientes_{sufijo}', ['Cliente', 'CUIT', 'Compras', 'Total', 'Ticket promedio', 'Ganancia', 'Deuda', 'Última compra'],
                    [[f['nombre'], f['cuit'], f['n'], f['total'], round(_f(f['ticket']), 2), f['ganancia'], f['deuda'],
                      timezone.localtime(f['ultima']).strftime('%d/%m/%Y') if f['ultima'] else ''] for f in _tabla_clientes(desde, hasta)])
    if tabla == 'inventario':
        return _csv('inventario', ['Producto', 'SKU', 'Categoría', 'Unidad', 'Stock', 'Stock crítico', 'Costo', 'Precio', 'Valor a costo', 'Valor a precio'],
                    [[p.nombre, p.sku or '', p.categoria.nombre if p.categoria else '', p.unidad_medida, p.stock_actual, p.stock_critico,
                      p.costo, p.precio, p.stock_actual * p.costo, p.stock_actual * p.precio]
                     for p in Producto.objects.select_related('categoria').order_by('nombre')])
    if tabla == 'presupuestos':
        qs = Presupuesto.objects.filter(fecha_creacion__date__gte=desde, fecha_creacion__date__lte=hasta).select_related('cliente', 'presupuestante')
        return _csv(f'presupuestos_{sufijo}', ['Número', 'Fecha', 'Cliente', 'Presupuestó', 'Total', 'Convertido en venta'],
                    [[p.id, timezone.localtime(p.fecha_creacion).strftime('%d/%m/%Y'), str(p.cliente), p.presupuestante.username if p.presupuestante else '',
                      p.total, 'Sí' if hasattr(p, 'venta_asociada') else 'No'] for p in qs])
    if tabla == 'obra':
        qs = SolicitudObra.objects.filter(creada__date__gte=desde, creada__date__lte=hasta)
        return _csv(f'solicitudes_obra_{sufijo}', ['Número', 'Fecha', 'Nombre', 'Teléfono', 'Email', 'Estado', 'Obra', 'Mensaje'],
                    [[s.id, timezone.localtime(s.creada).strftime('%d/%m/%Y %H:%M'), s.nombre, s.telefono, s.email,
                      s.get_estado_display(), s.resumen_elementos, s.mensaje] for s in qs])
    return None


# =====================================================================
# Vista
# =====================================================================

@login_required
def informes_view(request):
    desde, hasta, periodo = rango_desde_request(request)

    exp = request.GET.get('export')
    if exp:
        resp = exportar(exp, desde, hasta)
        if resp:
            return resp

    seccion = request.GET.get('s', 'resumen')
    if seccion not in dict(SECCIONES):
        seccion = 'resumen'

    if seccion == 'inventario':
        datos = seccion_inventario()
    else:
        datos = globals()[f'seccion_{seccion}'](desde, hasta)

    context = {
        'seccion': seccion,
        'secciones': SECCIONES,
        'periodos': PERIODOS,
        'periodo': periodo,
        'desde': desde,
        'hasta': hasta,
        'dias': (hasta - desde).days + 1,
        'd': datos,
        'exportable': seccion in ('ventas', 'productos', 'clientes', 'inventario', 'presupuestos', 'obra'),
    }
    if request.headers.get('HX-Request'):
        return render(request, 'informes/_cuerpo.html', context)
    return render(request, 'informes/index.html', context)
