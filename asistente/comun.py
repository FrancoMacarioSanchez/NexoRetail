"""Utilidades compartidas por las acciones y los borradores de Jarvis."""
import math
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from compras.servicios import UNIDAD_CORTA
from construccion.calculo import ladrillos_por_m2
from informes.templatetags.nx import pesos

from .buscador import buscar_por_nombre, normalizar
from .obra import fmt

CENTAVO = Decimal('0.01')
UNIDADES = {'UN', 'KG', 'M', 'M2', 'M3', 'L', 'PACK', 'BOL', 'PAL'}
POR_PIEZA = {'UN', 'PACK', 'BOL', 'PAL'}


class ErrorPedido(ValueError):
    """Algo del pedido no se puede hacer así. El texto se le muestra a la persona."""


def decimal(valor, defecto=None, maximo=Decimal('10000000000')):
    """Número no negativo que puede venir como texto y con coma. Lo que no se entiende devuelve `defecto`."""
    if valor in (None, '') or isinstance(valor, bool):
        return defecto
    texto = str(valor).strip().replace('$', '').replace(' ', '')
    if ',' in texto:  # 1.234,50
        texto = texto.replace('.', '').replace(',', '.')
    try:
        n = Decimal(texto)
    except ArithmeticError:
        return defecto
    if not n.is_finite() or n < 0 or n >= maximo:
        return defecto
    return n.quantize(CENTAVO, ROUND_HALF_UP)


def texto(params, clave, largo=200):
    valor = params.get(clave)
    return str(valor).strip()[:largo] if valor not in (None, False) and not isinstance(valor, (dict, list)) else ''


def lista(params, clave, maximo=200):
    valor = params.get(clave)
    return valor[:maximo] if isinstance(valor, list) else []


def entero(valor):
    try:
        n = int(str(valor).strip().lstrip('#'))
    except (TypeError, ValueError):
        return None
    return n if 0 < n < 2 ** 31 else None


def plural(n, uno, muchos=None):
    return f'{n} {uno if n == 1 else (muchos or uno + "s")}'


def con_iva(producto):
    return (producto.precio * (1 + producto.alicuota / 100)).quantize(CENTAVO, ROUND_HALF_UP)


def unidad(producto):
    return producto.get_unidad_medida_display().lower()


def cuantos(cantidad, u):
    """3 bolsas, 2,5 m³"""
    return f'{fmt(cantidad)} {UNIDAD_CORTA.get(u, u)}'


def convertir_cantidad(producto, cantidad, pedida):
    """Pasa «100 kg de cemento» a bolsas o «30 m² de porcelanato» a cajas, con los datos técnicos del producto.

    Devuelve (cantidad en la unidad de venta, nota, revisar).
    """
    pedida = str(pedida or '').strip().upper()
    vende = producto.unidad_medida
    if pedida not in UNIDADES or pedida == vende or (pedida in POR_PIEZA and vende in POR_PIEZA):
        return cantidad, '', False
    contenido, rol = producto.contenido_por_unidad, producto.rol_construccion
    por_pieza = None
    if pedida == 'KG':
        por_pieza = contenido if rol in ('CEMENTO', 'CAL') and contenido else producto.peso_kg
    elif pedida == 'M3' and rol in ('ARENA', 'PIEDRA'):
        por_pieza = contenido
    elif pedida == 'L' and rol == 'PINTURA':
        por_pieza = contenido
    elif pedida == 'M2' and rol == 'LADRILLO' and producto.largo_cm and producto.ancho_cm and producto.alto_cm:
        por_m2 = ladrillos_por_m2(float(producto.largo_cm), float(producto.ancho_cm), float(producto.alto_cm))[0]
        n = Decimal(math.ceil(float(cantidad) * por_m2 * 1.05))
        return n, f'{fmt(cantidad)} m² con 5 % de desperdicio', False
    elif pedida == 'M2':
        por_pieza = producto.rendimiento_m2
    if por_pieza and por_pieza > 0:
        n = (cantidad / por_pieza).to_integral_value(ROUND_CEILING)
        simbolo = UNIDAD_CORTA[pedida]
        return n, f'{fmt(cantidad)} {simbolo}, a {fmt(por_pieza, 3)} {simbolo} por {unidad(producto).split("/")[0].strip()}', False
    return cantidad, f'dice {UNIDAD_CORTA[pedida]} y se vende por {unidad(producto)}: revisá la cantidad', True


def buscar_proveedor(nombre='', cuit=''):
    """(proveedor, seguro). Primero por CUIT; si no, por el nombre."""
    from productos.models import Proveedor
    todos = list(Proveedor.objects.all())
    digitos = ''.join(c for c in str(cuit or '') if c.isdigit())
    if len(digitos) == 11:
        for p in todos:
            if ''.join(c for c in p.cuit or '' if c.isdigit()) == digitos:
                return p, True
    if not normalizar(nombre):
        return None, False
    encontrados = buscar_por_nombre([(p, p.nombre) for p in todos], nombre)
    return (encontrados[0], True) if encontrados else (None, False)


def buscar_clientes(nombre, maximo=8):
    from sales.models import Cliente
    digitos = ''.join(c for c in nombre if c.isdigit())
    if len(digitos) >= 7:
        por_cuit = list(Cliente.objects.filter(cuit__contains=digitos)[:maximo])
        if por_cuit:
            return por_cuit
    if not normalizar(nombre):
        return []
    return buscar_por_nombre([(c, str(c)) for c in Cliente.objects.all()], nombre)[:maximo]


def tarjeta(respuesta='', **partes):
    """Lo que dibuja el chat. Partes: medidas, tabla, items, avisos, enlaces, botones, borrador."""
    return {'respuesta': respuesta, **{k: v for k, v in partes.items() if v}}


def boton(texto_boton, accion, **parametros):
    return {'texto': texto_boton, 'accion': accion, 'parametros': parametros}


def enlace(texto_enlace, url, **extra):
    return {'texto': texto_enlace, 'url': url, **extra}


__all__ = ['ErrorPedido', 'boton', 'buscar_clientes', 'buscar_proveedor', 'con_iva', 'convertir_cantidad', 'cuantos', 'decimal', 'enlace',
           'entero', 'fmt', 'lista', 'pesos', 'plural', 'tarjeta', 'texto', 'unidad']
