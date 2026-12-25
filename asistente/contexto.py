"""Lo que Jarvis necesita saber para entender un pedido. Viaja al servicio de Jarvis en cada mensaje.

Va lo mínimo: nunca precios, costos, stock ni la lista de clientes. De los productos, solo los nombres de los de obra.
"""
from django.db.models import Count
from django.utils import timezone

from productos.models import Producto, Proveedor

from . import borradores
from .acciones import ACCIONES
from .models import Calculo, Mensaje

CHARLA = 8            # mensajes anteriores que se recuerdan
MAX_PROVEEDORES = 80
MAX_POR_ROL = 15
DIAS = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')


def _turno(m):
    turno = {'quien': 'persona' if m.propio else 'jarvis', 'texto': m.texto[:600]}
    tabla = (m.tarjeta or {}).get('tabla')
    if tabla and not m.propio:  # para entender «el segundo» o «ese»
        turno['mostro'] = [str(f[0].get('texto') if isinstance(f[0], dict) else f[0])[:80] for f in tabla['filas'][:12] if f]
    return turno


def _productos_obra():
    salida = {}
    for rol, nombre in (Producto.objects.exclude(rol_construccion='').annotate(n=Count('detalleventa'))
                        .order_by('rol_construccion', '-n').values_list('rol_construccion', 'nombre')):
        if len(salida.setdefault(rol, [])) < MAX_POR_ROL:
            salida[rol].append(nombre)
    return salida


def armar(usuario):
    hoy = timezone.localdate()
    abierto = borradores.abierto(usuario)
    calculo = Calculo.objects.filter(usuario=usuario).first()
    contexto = {
        'fecha': f'{DIAS[hoy.weekday()]} {hoy.isoformat()}',
        'acciones': [{'clave': a.clave, 'para': a.descripcion, 'parametros': a.parametros} for a in ACCIONES.values() if a.descripcion],
        'charla': [_turno(m) for m in reversed(Mensaje.objects.filter(usuario=usuario).order_by('-id')[:CHARLA])],
        'borrador_abierto': borradores.BORRADORES[abierto.tipo].resumen(abierto) if abierto else None,
        'proveedores': list(Proveedor.objects.annotate(n=Count('compras')).order_by('-n', 'nombre').values_list('nombre', flat=True)[:MAX_PROVEEDORES]),
        'productos_de_obra': _productos_obra(),
    }
    if calculo:
        contexto['ultimo_calculo_de_obra'] = [
            {k: v for k, v in e.items() if k in ('nombre', 'tipo', 'largo', 'ancho', 'alto', 'espesor_cm', 'caras', 'manos')}
            | ({'aberturas': [{k: a[k] for k in ('tipo', 'ancho', 'alto')} for a in e['aberturas']]} if e.get('aberturas') else {})
            for e in calculo.proyecto.get('elementos', [])[:30]]
    return contexto
