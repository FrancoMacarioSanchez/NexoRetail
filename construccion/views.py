import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.db import connection
from django.forms import modelformset_factory
from django.http import Http404, HttpResponse, JsonResponse
from django.utils import timezone
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from productos.models import Producto

from .calculo import ErrorCalculo, calcular_proyecto
from .informe_pdf import generar_informe
from .forms import MezclaForm
from .models import Mezcla, SolicitudObra


CAMPOS_PRODUCTO = (
    'id', 'nombre', 'sku', 'precio', 'alicuota', 'unidad_medida', 'stock_actual',
    'rol_construccion', 'largo_cm', 'ancho_cm', 'alto_cm', 'peso_kg',
    'contenido_por_unidad', 'rendimiento_m2',
)

# Lo único que ve el público de cada producto (sin precio ni stock)
CAMPOS_PRODUCTO_PUBLICO = ('id', 'nombre', 'rol_construccion', 'unidad_medida',
                           'largo_cm', 'ancho_cm', 'alto_cm')

# Lo que se borra del resultado antes de mandarlo a la calculadora pública
CAMPOS_PRIVADOS_MATERIAL = ('precio', 'alicuota', 'subtotal', 'subtotal_con_iva',
                            'stock', 'stock_suficiente')

MAX_ELEMENTOS_PUBLICO = 30
MAX_SOLICITUDES_POR_HORA = 5


def _productos_obra():
    """Productos marcados con un uso en obra, como dicts serializables."""
    qs = (
        Producto.objects
        .exclude(rol_construccion='')
        .order_by('rol_construccion', 'nombre')
        .values(*CAMPOS_PRODUCTO)
    )
    return {
        p['id']: {k: (float(v) if hasattr(v, 'as_tuple') else v) for k, v in p.items()}
        for p in qs
    }


def _mezclas():
    return {m.id: m.como_dict() for m in Mezcla.objects.filter(activo=True)}


def _leer_json(request):
    try:
        datos = json.loads(request.body or b'{}')
    except (ValueError, UnicodeDecodeError):
        return None
    return datos if isinstance(datos, dict) else None


def _nombre_comercio():
    tenant = getattr(connection, 'tenant', None)
    return getattr(tenant, 'nombre', None) or 'Nuestro corralón'


def _datos_comercio():
    tenant = getattr(connection, 'tenant', None)
    return {
        'nombre': _nombre_comercio(),
        'telefono': getattr(tenant, 'telefono', '') or '',
        'email': getattr(tenant, 'email', '') or '',
        'direccion': (getattr(tenant, 'direccion', '') or '').replace('generic', ''),
    }


def resultado_publico(resultado):
    """Quita precios, stock y totales del resultado del cálculo."""
    materiales = []
    for m in resultado.get('materiales', []):
        materiales.append({k: v for k, v in m.items() if k not in CAMPOS_PRIVADOS_MATERIAL})
    advertencias = [a for a in resultado.get('advertencias', []) if 'cargale' not in a]
    return {
        'elementos': resultado.get('elementos', []),
        'materiales': materiales,
        'advertencias': advertencias,
    }


# =====================================================================
# INTERNO
# =====================================================================

@login_required
def previsualizador_view(request):
    productos = _productos_obra()
    mezclas = _mezclas()
    context = {
        'productos_json': list(productos.values()),
        'mezclas_json': list(mezclas.values()),
        'hay_productos': bool(productos),
    }
    return render(request, 'construccion/previsualizador.html', context)


@login_required
@require_POST
def calcular_view(request):
    datos = _leer_json(request)
    if datos is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)
    try:
        resultado = calcular_proyecto(datos, _productos_obra(), _mezclas())
    except ErrorCalculo as e:
        return JsonResponse({'error': str(e)}, status=400)
    return JsonResponse(resultado)


MezclaFormSet = modelformset_factory(Mezcla, form=MezclaForm, extra=1, can_delete=True)


@login_required
def mezclas_view(request):
    if request.method == 'POST':
        formset = MezclaFormSet(request.POST, queryset=Mezcla.objects.all())
        if formset.is_valid():
            formset.save()
            messages.success(request, 'Mezclas actualizadas.')
            return redirect('obra_mezclas')
    else:
        formset = MezclaFormSet(queryset=Mezcla.objects.all())
    return render(request, 'construccion/mezclas.html', {'formset': formset})


@login_required
def solicitudes_view(request):
    estado = request.GET.get('estado', '')
    qs = SolicitudObra.objects.all()
    if estado:
        qs = qs.filter(estado=estado)

    productos = _productos_obra()
    solicitudes = []
    for s in qs[:200]:
        # Precios actuales, para pasar la solicitud al POS
        items = []
        for m in s.materiales or []:
            p = productos.get(m.get('producto_id'))
            if p and m.get('unidades'):
                items.append({'producto_id': p['id'], 'nombre': p['nombre'],
                              'cantidad': m['unidades'], 'precio': p['precio'],
                              'alicuota': p['alicuota']})
        solicitudes.append({'obj': s, 'items_pos': items})

    conteos = {k: SolicitudObra.objects.filter(estado=k).count() for k, _ in SolicitudObra.ESTADO_CHOICES}
    return render(request, 'construccion/solicitudes.html', {
        'solicitudes': solicitudes,
        'estado_actual': estado,
        'estados': SolicitudObra.ESTADO_CHOICES,
        'conteos': conteos,
        'total': sum(conteos.values()),
    })


@login_required
@require_POST
def solicitud_estado_view(request, pk):
    solicitud = get_object_or_404(SolicitudObra, pk=pk)
    estado = request.POST.get('estado')
    if estado in dict(SolicitudObra.ESTADO_CHOICES):
        solicitud.estado = estado
    if 'notas_internas' in request.POST:
        solicitud.notas_internas = request.POST.get('notas_internas', '')[:2000]
    solicitud.save()
    messages.success(request, f'Solicitud #{solicitud.pk} actualizada.')
    return redirect(request.POST.get('volver') or 'obra_solicitudes')


# =====================================================================
# PÚBLICO (sin login, sin precios)
# =====================================================================

@ensure_csrf_cookie
def calculadora_publica_view(request):
    productos = [
        {k: (float(v) if hasattr(v, 'as_tuple') else v) for k, v in p.items()}
        for p in Producto.objects.exclude(rol_construccion='')
        .order_by('rol_construccion', 'nombre').values(*CAMPOS_PRODUCTO_PUBLICO)
    ]
    mezclas = [{'id': m.id, 'nombre': m.nombre, 'uso': m.uso}
               for m in Mezcla.objects.filter(activo=True)]
    return render(request, 'construccion/publica.html', {
        'productos_json': productos,
        'mezclas_json': mezclas,
        'comercio': _datos_comercio(),
    })


def _calcular_publico(datos):
    elementos = datos.get('elementos') or []
    if not isinstance(elementos, list) or len(elementos) > MAX_ELEMENTOS_PUBLICO:
        raise ErrorCalculo(f'Podés cargar hasta {MAX_ELEMENTOS_PUBLICO} partes de obra.')
    return calcular_proyecto(datos, _productos_obra(), _mezclas())


@require_POST
def calcular_publico_view(request):
    datos = _leer_json(request)
    if datos is None:
        return JsonResponse({'error': 'Datos inválidos.'}, status=400)
    try:
        resultado = _calcular_publico(datos)
    except ErrorCalculo as e:
        return JsonResponse({'error': str(e)}, status=400)
    return JsonResponse(resultado_publico(resultado))


def _ip(request):
    # Nginx pone X-Real-IP con la IP real. El primer valor de X-Forwarded-For lo puede inventar el
    # cliente (y así saltarse el límite por IP); el último lo agrega Nginx.
    real = request.META.get('HTTP_X_REAL_IP', '').strip()
    if real:
        return real
    reenviada = [x.strip() for x in request.META.get('HTTP_X_FORWARDED_FOR', '').split(',') if x.strip()]
    return (reenviada[-1] if reenviada else request.META.get('REMOTE_ADDR')) or None


@require_POST
def solicitar_publico_view(request):
    datos = _leer_json(request)
    if datos is None:
        return JsonResponse({'error': 'Datos inválidos.'}, status=400)

    # Campo trampa: los humanos no lo ven, los bots lo completan
    if datos.get('sitio_web'):
        return JsonResponse({'ok': True})

    nombre = str(datos.get('nombre') or '').strip()[:120]
    telefono = str(datos.get('telefono') or '').strip()[:40]
    email = str(datos.get('email') or '').strip()[:254]
    mensaje = str(datos.get('mensaje') or '').strip()[:2000]
    proyecto = datos.get('proyecto') if isinstance(datos.get('proyecto'), dict) else {}

    errores = {}
    if len(nombre) < 2:
        errores['nombre'] = 'Ingresá tu nombre.'
    if not telefono and not email:
        errores['contacto'] = 'Dejanos un teléfono o un email para responderte.'
    if email:
        try:
            validate_email(email)
        except ValidationError:
            errores['email'] = 'El email no es válido.'
    if not proyecto.get('elementos'):
        errores['proyecto'] = 'Cargá al menos una parte de la obra.'
    if errores:
        return JsonResponse({'errores': errores}, status=400)

    ip = _ip(request)
    clave = f'nexo-solicitud-{connection.schema_name if hasattr(connection, "schema_name") else ""}-{ip}'
    enviados = cache.get(clave, 0)
    if enviados >= MAX_SOLICITUDES_POR_HORA:
        return JsonResponse({'error': 'Recibimos varias solicitudes desde tu conexión. Probá de nuevo más tarde.'}, status=429)

    try:
        resultado = resultado_publico(_calcular_publico(proyecto))
    except ErrorCalculo as e:
        return JsonResponse({'error': str(e)}, status=400)

    # Guardamos solo lo necesario del proyecto
    proyecto_limpio = {'basicos': proyecto.get('basicos') or {}, 'elementos': proyecto.get('elementos')}
    solicitud = SolicitudObra.objects.create(
        nombre=nombre, telefono=telefono, email=email, mensaje=mensaje,
        proyecto=proyecto_limpio, materiales=resultado['materiales'], ip=ip,
    )
    cache.set(clave, enviados + 1, 3600)
    return JsonResponse({'ok': True, 'numero': solicitud.pk})


# =====================================================================
# INFORME PDF DE LA OBRA
# =====================================================================

def _proyecto_limpio(proyecto):
    proyecto = proyecto if isinstance(proyecto, dict) else {}
    elementos = proyecto.get('elementos') if isinstance(proyecto.get('elementos'), list) else []
    basicos = proyecto.get('basicos') if isinstance(proyecto.get('basicos'), dict) else {}
    return {'basicos': basicos, 'elementos': elementos}


def snapshot_obra(proyecto):
    """Foto de la obra con el cálculo y los precios del momento (se guarda en el presupuesto)."""
    limpio = _proyecto_limpio(proyecto)
    resultado = calcular_proyecto(limpio, _productos_obra(), _mezclas())
    return {'proyecto': limpio, 'resultado': resultado, 'fecha': timezone.now().isoformat()}


def _mezclas_todas():
    return {m.id: m.como_dict() for m in Mezcla.objects.all()}


def _pdf(contenido, nombre):
    resp = HttpResponse(contenido, content_type='application/pdf')
    resp['Content-Disposition'] = f'attachment; filename="{nombre}"'
    return resp


@login_required
@require_POST
def informe_view(request):
    datos = _leer_json(request)
    if datos is None:
        return JsonResponse({'error': 'JSON inválido.'}, status=400)
    proyecto = _proyecto_limpio(datos.get('proyecto', datos))
    if not proyecto['elementos']:
        return JsonResponse({'error': 'La obra no tiene partes cargadas.'}, status=400)
    try:
        resultado = calcular_proyecto(proyecto, _productos_obra(), _mezclas())
    except ErrorCalculo as e:
        return JsonResponse({'error': str(e)}, status=400)
    pdf = generar_informe(proyecto, resultado, _productos_obra(), _mezclas_todas(),
                          comercio=_nombre_comercio(), cliente=str(datos.get('cliente') or '')[:120],
                          titulo='Informe de obra', con_precios=True)
    return _pdf(pdf, f'informe-obra-{timezone.localdate():%Y%m%d}.pdf')


@require_POST
def informe_publico_view(request):
    datos = _leer_json(request)
    if datos is None:
        return JsonResponse({'error': 'Datos inválidos.'}, status=400)
    proyecto = _proyecto_limpio(datos.get('proyecto', datos))
    if not proyecto['elementos']:
        return JsonResponse({'error': 'Cargá al menos una parte de la obra.'}, status=400)
    try:
        resultado = resultado_publico(_calcular_publico(proyecto))
    except ErrorCalculo as e:
        return JsonResponse({'error': str(e)}, status=400)
    pdf = generar_informe(proyecto, resultado, _productos_obra(), _mezclas_todas(),
                          comercio=_nombre_comercio(), titulo='Cálculo de materiales', con_precios=False)
    return _pdf(pdf, f'materiales-obra-{timezone.localdate():%Y%m%d}.pdf')


@login_required
def presupuesto_informe_obra_view(request, pk):
    from sales.models import Presupuesto
    presupuesto = get_object_or_404(Presupuesto, pk=pk)
    obra = presupuesto.obra or {}
    if not obra.get('proyecto'):
        raise Http404('Este presupuesto no se armó desde el previsualizador de obra.')
    pdf = generar_informe(obra['proyecto'], obra.get('resultado') or {}, _productos_obra(), _mezclas_todas(),
                          comercio=_nombre_comercio(), titulo='Informe de obra',
                          cliente=str(presupuesto.cliente), referencia=f'Presupuesto #{presupuesto.pk:05d}',
                          con_precios=True)
    return _pdf(pdf, f'informe-obra-presupuesto-{presupuesto.pk:05d}.pdf')
