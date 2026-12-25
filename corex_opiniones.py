"""Opiniones de los usuarios → CoreX Hub (Staff → Opiniones).

Este archivo es el mismo en todos los SaaS: se edita en CoreXit `sdk/opiniones/` y se copia (ver su LEEME.md).
El Hub decide a quién le toca y guarda las respuestas; acá no hay tablas ni migraciones. El navegador nunca habla con el
Hub: le pide a esta vista, que completa quién es la persona, así nadie puede opinar en nombre de otro.

settings:  COREX_OPINIONES_IDENTIDAD = 'modulo.funcion'   # fn(request) -> dict, o None si no hay que preguntarle
           (dict: usuario_id, usuario, desde [alta de la cuenta] y, si hay, nombre, rol, tenant, tenant_nombre)
           Usa COREX_HUB_URL / COREX_HUB_INGEST_TOKEN (o HUB_URL / HUB_INGEST_TOKEN). Sin token no pregunta nunca.
"""
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from django.http import JsonResponse
from django.utils.module_loading import import_string
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

log = logging.getLogger(__name__)
ESPERA = 5      # segundos: si el Hub no contesta, la app sigue y el navegador reintenta después


class HubNoDisponible(Exception):
    pass


def _ajuste(*nombres):
    return next((v for v in (str(getattr(settings, n, '') or '').strip() for n in nombres) if v), '')


def _hub(ruta, datos):
    """(status, respuesta). Red caída o error del Hub: HubNoDisponible."""
    url, token = _ajuste('COREX_HUB_URL', 'HUB_URL').rstrip('/'), _ajuste('COREX_HUB_INGEST_TOKEN', 'HUB_INGEST_TOKEN')
    if not (url and token):
        raise HubNoDisponible('sin configurar')
    if '://' not in url:
        url = f'http://{url}'
    pedido = urllib.request.Request(f'{url}/api/v1/opiniones/{ruta}', data=json.dumps(datos).encode(), method='POST',
                                    headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(pedido, timeout=ESPERA) as r:
            return r.status, json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as e:
        if e.code == 400:
            return 400, {}
        log.warning('Opiniones: el Hub respondió %s', e.code)
        raise HubNoDisponible(str(e.code)) from e
    except (OSError, ValueError) as e:
        log.warning('Opiniones: no se pudo hablar con el Hub (%s)', e)
        raise HubNoDisponible(str(e)) from e


def _quien(request):
    d = import_string(settings.COREX_OPINIONES_IDENTIDAD)(request)
    if not d:
        return None
    desde = d.get('desde')
    return {**{k: str(v) for k, v in d.items() if v not in (None, '')}, 'desde': desde.isoformat() if desde else ''}


def _texto(valor, largo):
    return valor.strip()[:largo] if isinstance(valor, str) else ''


@never_cache
@require_http_methods(['GET', 'POST'])
def opiniones(request):
    """GET ?minutos=<uso> → {"pregunta": {...} | null}.  POST {puntaje, comentario, clave, pregunta, pantalla, referencia}."""
    quien = _quien(request)
    if request.method == 'GET':
        minutos = request.GET.get('minutos', '')
        if not quien or not (minutos.isascii() and minutos.isdigit() and len(minutos) < 9):
            return JsonResponse({'pregunta': None})
        try:
            _, r = _hub('pregunta/', {**quien, 'minutos': int(minutos)})
        except HubNoDisponible:
            r = {}
        return JsonResponse({'pregunta': r.get('pregunta')})
    if not quien:
        return JsonResponse({'detail': 'Entrá con tu usuario para opinar.'}, status=403)
    try:
        d = json.loads(request.body or b'{}')
    except ValueError:
        d = None
    puntaje = d.get('puntaje') if isinstance(d, dict) else 0
    if puntaje is not None and (type(puntaje) is not int or not 1 <= puntaje <= 5):
        return JsonResponse({'detail': 'Elegí de 1 a 5.'}, status=400)
    datos = {**quien, 'puntaje': puntaje, 'comentario': _texto(d.get('comentario'), 1000), 'clave': _texto(d.get('clave'), 30),
             'pregunta': _texto(d.get('pregunta'), 200), 'pantalla': _texto(d.get('pantalla'), 200),
             'referencia': _texto(d.get('referencia'), 64)}
    try:
        status, _ = _hub('', datos)
    except HubNoDisponible:
        return JsonResponse({'detail': 'No pudimos mandar tu opinión. Se reintenta sola.'}, status=503)
    return JsonResponse({'ok': status < 400}, status=201 if status < 400 else 400)
