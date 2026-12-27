import json
import re
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Count, F, Q, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST

from core.roles import es_gerencia
from productos.models import Producto, Proveedor

from .models import Compra
from .servicios import ErrorCompra, cancelar, crear_compra, recibir, sugerir_reposicion, texto_pedido


def _comercio():
    return getattr(getattr(connection, 'tenant', None), 'nombre', '') or ''


def _whatsapp(telefono):
    """Número argentino para wa.me. Sin código de país se le agrega 54 9 (celular)."""
    digitos = re.sub(r'\D', '', telefono or '').lstrip('0')
    if len(digitos) < 8:
        return ''
    return digitos if digitos.startswith('54') else f'549{digitos}'


@login_required
def compras_view(request):
    estado, q = request.GET.get('estado', ''), request.GET.get('q', '').strip()
    base = Compra.objects.all()
    if q:
        filtro = Q(proveedor__nombre__icontains=q) | Q(proveedor_nombre__icontains=q) | Q(comprobante__icontains=q)
        if q.lstrip('#').isdigit() and len(q) < 10:
            filtro |= Q(pk=int(q.lstrip('#')))
        base = base.filter(filtro)
    conteos = dict(base.values_list('estado').annotate(n=Count('id')).order_by())
    compras = base.select_related('proveedor').annotate(
        renglones=Count('detalles'), neto=Sum(F('detalles__cantidad') * F('detalles__costo_unitario'))).order_by('-id')
    if estado in dict(Compra.ESTADO_CHOICES):
        compras = compras.filter(estado=estado)
    else:
        estado = ''
    return render(request, 'compras/lista.html', {
        'page_obj': Paginator(compras, 20).get_page(request.GET.get('page')),
        'query': q, 'estado_actual': estado, 'total': sum(conteos.values()),
        'estados': [(clave, nombre, conteos.get(clave, 0)) for clave, nombre in Compra.ESTADO_CHOICES],
    })


@login_required
def compra_nueva_view(request):
    if request.method == 'POST':
        try:
            datos = json.loads(request.body or b'{}')
            lineas = datos.get('lineas')
            if not isinstance(lineas, list):
                raise ErrorCompra('Agregá al menos un producto.')
            proveedor = Proveedor.objects.filter(pk=datos.get('proveedor_id') or 0).first()
            if not proveedor:
                raise ErrorCompra('Elegí el proveedor.')
            compra = crear_compra(proveedor, lineas, request.user, fecha_esperada=parse_date(datos.get('fecha_esperada') or ''),
                                  notas=str(datos.get('notas') or '')[:2000])
        except ErrorCompra as e:
            return JsonResponse({'error': str(e)}, status=400)
        except (ValueError, KeyError, TypeError, AttributeError):
            return JsonResponse({'error': 'No pude leer la compra. Recargá la pantalla y probá de nuevo.'}, status=400)
        messages.success(request, f'Compra #{compra.pk} registrada.')
        return JsonResponse({'url': reverse('compra_detalle', args=[compra.pk])})

    elegido = request.GET.get('proveedor', '')
    proveedor = Proveedor.objects.filter(pk=elegido).first() if elegido.isdigit() else None
    lineas = []
    if request.GET.get('reponer'):
        for grupo in sugerir_reposicion(proveedor):
            if proveedor or not grupo['proveedor']:
                lineas = [_linea(i['producto'], i['cantidad']) for i in grupo['items']]
    return render(request, 'compras/nueva.html', {
        'proveedores': Proveedor.objects.order_by('nombre'), 'proveedor': proveedor, 'lineas': lineas,
    })


def _linea(p, cantidad=1):
    return {'producto_id': p.pk, 'nombre': p.nombre, 'sku': p.sku or '', 'unidad': p.unidad_medida,
            'costo': float(p.costo), 'stock': float(p.stock_actual), 'cantidad': float(cantidad)}


@login_required
@require_GET
def buscar_productos_view(request):
    q = request.GET.get('q', '').strip()
    if len(q) < 2:
        return JsonResponse({'productos': []})
    productos = Producto.objects.filter(Q(nombre__icontains=q) | Q(sku__icontains=q) | Q(codigo_barras=q)).order_by('nombre')[:12]
    return JsonResponse({'productos': [_linea(p) for p in productos]})


@login_required
def compra_detalle_view(request, pk):
    compra = get_object_or_404(Compra.objects.select_related('proveedor', 'creada_por'), pk=pk)
    pedido = texto_pedido(compra, _comercio())
    numero = _whatsapp(compra.proveedor.telefono) if compra.proveedor else ''
    return render(request, 'compras/detalle.html', {
        'compra': compra, 'detalles': compra.detalles.select_related('producto'), 'pedido': pedido,
        'whatsapp': f'https://wa.me/{numero}?text={quote(pedido)}',
    })


@login_required
@require_POST
def compra_recibir_view(request, pk):
    compra = get_object_or_404(Compra, pk=pk)
    gerencia = es_gerencia(request.user)
    # Quien no es gerencia recibe cantidades: el costo es el del pedido y los precios no se tocan.
    lineas = [{'producto_id': d.producto_id, 'cantidad': request.POST.get(f'cantidad_{d.pk}') or 0,
               'costo': (request.POST.get(f'costo_{d.pk}') or 0) if gerencia else d.costo_unitario} for d in compra.detalles.all()]
    try:
        compra = recibir(compra, lineas, request.POST.get('comprobante', '').strip(), gerencia and request.POST.get('mantener_margen') == '1',
                         version=request.POST.get('version', ''))
    except ErrorCompra as e:
        messages.error(request, str(e))
    else:
        messages.success(request, 'Mercadería recibida: el stock ya está actualizado.' if not compra.pendiente
                         else 'Recepción parcial guardada. Lo que falta sigue pendiente.')
    return redirect('compra_detalle', pk=pk)


@login_required
@require_POST
def compra_cancelar_view(request, pk):
    try:
        cancelar(get_object_or_404(Compra, pk=pk))
        messages.success(request, f'Compra #{pk} cerrada.')
    except ErrorCompra as e:
        messages.error(request, str(e))
    return redirect('compra_detalle', pk=pk)


@login_required
def reposicion_view(request):
    grupos = sugerir_reposicion()
    return render(request, 'compras/reposicion.html', {'grupos': grupos, 'total': sum(g['total'] for g in grupos)})
