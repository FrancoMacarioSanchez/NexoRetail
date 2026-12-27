"""API del chat de Jarvis (la usa static/jarvis/jarvis.js). Cada persona ve solo su charla y sus borradores."""
import json
import logging

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from core.jarvis import JarvisError, interpretar
from core.roles import es_gerencia

from . import borradores
from .acciones import ACCIONES, ejecutar
from .buscador import Buscador
from .comun import ErrorPedido, tarjeta
from .contexto import armar
from .models import Borrador, Mensaje

log = logging.getLogger(__name__)

MAX_TEXTO = 4000
MAX_ARCHIVO = 10 * 1024 * 1024
TIPOS_ARCHIVO = {'application/pdf', 'image/jpeg', 'image/png', 'image/webp'}
HISTORIAL = 30       # mensajes que se muestran al abrir
GUARDADOS = 300      # por persona; lo anterior se borra

SUGERENCIAS = [
    'Presupuesto: 500 ladrillos huecos del 12, 20 bolsas de cemento y 3 m³ de arena',
    'Materiales para una pieza de 4 x 3 con una puerta y una ventana: paredes, revoque y piso',
    {'texto': '¿Qué hay que reponer?', 'accion': 'reponer', 'parametros': {}},
    {'texto': '¿Cuánto se vendió hoy?', 'accion': 'resumen_ventas', 'parametros': {'periodo': 'hoy'}},
]


def _guardar(usuario, texto, propio=False, partes=None, accion=''):
    return Mensaje.objects.create(usuario=usuario, propio=propio, texto=texto, tarjeta=partes or {}, accion=accion[:40])


def _podar(usuario):
    limite = Mensaje.objects.filter(usuario=usuario).order_by('-id').values_list('id', flat=True)[GUARDADOS:GUARDADOS + 1]
    if limite:
        Mensaje.objects.filter(usuario=usuario, id__lte=limite[0]).delete()


def _dibujar(m, abiertos=None):
    """Mensaje listo para el chat. El borrador se arma en el momento, con los precios y el stock de ahora."""
    datos = {'id': m.pk, 'propio': m.propio, 'texto': m.texto, **(m.tarjeta or {})}
    borrador_id = datos.pop('borrador_id', None)
    if borrador_id:
        b = (abiertos or {}).get(borrador_id) if abiertos is not None else Borrador.objects.filter(pk=borrador_id).first()
        if b and b.estado == Borrador.ABIERTO:
            datos['borrador'] = borradores.como_tarjeta(b)
        else:
            datos['nota'] = 'Confirmado' if b and b.estado == Borrador.HECHO else 'Borrador descartado'
            datos.pop('avisos', None)
    return datos


def _responder(usuario, resultado, accion=''):
    """Guarda lo que contestó una acción y lo devuelve listo para dibujar."""
    partes = dict(resultado)
    texto = partes.pop('respuesta', '')
    b = partes.pop('borrador', None)
    if b:
        partes['borrador_id'] = b.pk
    m = _guardar(usuario, texto, partes=partes, accion=accion)
    _podar(usuario)
    return JsonResponse({'mensaje': _dibujar(m)})


def _json(valor):
    if isinstance(valor, dict):
        return valor
    try:
        datos = json.loads(valor or '{}')
    except (TypeError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _datos(request):
    """El chat manda JSON, o multipart cuando hay un archivo."""
    if (request.content_type or '').startswith('multipart/'):
        return {'mensaje': request.POST.get('mensaje', ''), 'borrador': _json(request.POST.get('borrador'))}
    try:
        return _json(request.body.decode())
    except UnicodeDecodeError:
        return {}


def _guardar_cambios_abiertos(usuario, enviado):
    """Lo que la persona ya tocó en la tarjeta no se pierde al pedirle otro cambio a Jarvis."""
    enviado = _json(enviado)
    b = borradores.abierto(usuario)
    if b and str(enviado.get('id')) == str(b.pk):
        borradores.aplicar_cambios(b, enviado)


@login_required
@require_GET
def estado_view(request):
    mensajes = list(reversed(Mensaje.objects.filter(usuario=request.user).order_by('-id')[:HISTORIAL]))
    ids = [m.tarjeta['borrador_id'] for m in mensajes if (m.tarjeta or {}).get('borrador_id')]
    abiertos = Borrador.objects.filter(usuario=request.user).in_bulk(ids)
    return JsonResponse({
        'mensajes': [_dibujar(m, abiertos) for m in mensajes], 'sugerencias': SUGERENCIAS,
        'activo': True, 'archivos': True, 'max_texto': MAX_TEXTO, 'marcador': 'Escribí o mandá una foto',
        'bienvenida': 'Hola, soy Jarvis. Armo presupuestos y compras, calculo áreas y materiales, y leo facturas o listas en una foto.',
    })


@login_required
@require_POST
def mensaje_view(request):
    datos, archivo = _datos(request), request.FILES.get('archivo')
    texto = str(datos.get('mensaje') or '').strip()[:MAX_TEXTO]
    accion = str(datos.get('accion') or '')
    if archivo and (archivo.content_type not in TIPOS_ARCHIVO or archivo.size > MAX_ARCHIVO):
        return JsonResponse({'error': 'Puedo leer fotos (JPG, PNG o WEBP) y PDF de hasta 10 MB.'}, status=400)
    if not (texto or archivo or accion):
        return JsonResponse({'error': 'Escribime qué necesitás.'}, status=400)
    if accion and accion not in ACCIONES:
        return JsonResponse({'error': 'Esa acción ya no existe. Recargá la página.'}, status=400)

    _guardar_cambios_abiertos(request.user, datos.get('borrador'))
    contexto = None if accion else armar(request.user)  # antes de guardar el mensaje, para no repetirlo en la charla
    _guardar(request.user, texto or (f'📎 {archivo.name[:120]}' if archivo else ACCIONES[accion].clave), propio=True,
             partes={'archivo': archivo.name[:120]} if archivo and texto else None)

    respuesta, parametros = '', datos.get('parametros')
    if not accion:
        try:
            r = interpretar('asistente', request.user.get_username(), texto, archivo, contexto)
        except JarvisError as e:
            return _responder(request.user, tarjeta(str(e)), 'error')
        accion, parametros = str(r.get('accion') or ''), r.get('parametros')
        respuesta = str(r.get('respuesta') or '')[:2000]
    try:
        with transaction.atomic():
            resultado = ejecutar(request.user, accion, parametros, respuesta)
    except ErrorPedido as e:
        resultado = tarjeta(str(e))
    except Exception:  # la IA puede mandar cualquier cosa: la charla no se corta, el error queda en el log
        log.exception('Jarvis: falló la acción %s', accion)
        resultado = tarjeta('No pude resolver ese pedido. Probá decirlo de otra forma o con menos cosas juntas.')
    return _responder(request.user, resultado, accion)


@login_required
@require_GET
def productos_view(request):
    """Buscador de la tarjeta: para cambiar un producto que Jarvis no reconoció o agregar otro."""
    q = request.GET.get('q', '').strip()[:100]
    if len(q) < 2:
        return JsonResponse({'productos': []})
    compra = request.GET.get('compra') == '1' and es_gerencia(request.user)  # con compra=1 se ven costos
    return JsonResponse({'productos': [borradores.opcion(p, compra) for p in Buscador().buscar(q, maximo=8).opciones]})


@login_required
@require_POST
def confirmar_view(request):
    datos = _datos(request)
    try:
        resultado = borradores.confirmar(request.user, datos.get('id'), datos)
    except ErrorPedido as e:
        return JsonResponse({'error': str(e)}, status=400)
    return _responder(request.user, resultado, 'confirmar')


@login_required
@require_POST
def descartar_view(request):
    try:
        borradores.descartar(request.user, _datos(request).get('id'))
    except ErrorPedido as e:
        return JsonResponse({'error': str(e)}, status=400)
    return JsonResponse({'ok': True})


@login_required
@require_POST
def limpiar_view(request):
    """Charla nueva: borra los mensajes y descarta lo que quedó sin confirmar. Lo ya hecho no se toca."""
    Mensaje.objects.filter(usuario=request.user).delete()
    abierto = borradores.abierto(request.user)
    if abierto:
        borradores.descartar(request.user, abierto.pk)
    return JsonResponse({'ok': True})
