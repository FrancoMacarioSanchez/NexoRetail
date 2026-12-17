from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


def _numero(valor, decimales):
    try:
        n = Decimal(str(valor if valor not in (None, '') else 0))
    except (InvalidOperation, ValueError):
        return str(valor)
    texto = f'{n:,.{decimales}f}'
    return texto.replace(',', '§').replace('.', ',').replace('§', '.')


@register.filter
def pesos(valor, decimales=0):
    """1234567.8 -> $ 1.234.568 (formato argentino)."""
    try:
        decimales = int(decimales)
    except (TypeError, ValueError):
        decimales = 0
    return f'$ {_numero(valor, decimales)}'


@register.filter
def numero(valor, decimales=0):
    try:
        decimales = int(decimales)
    except (TypeError, ValueError):
        decimales = 0
    return _numero(valor, decimales)


@register.filter
def porcentaje_de(parte, total):
    try:
        return round(float(parte) / float(total) * 100, 1) if float(total) else 0
    except (TypeError, ValueError, ZeroDivisionError):
        return 0


@register.filter(name='abs')
def valor_absoluto(valor):
    try:
        return abs(valor)
    except TypeError:
        return valor


@register.filter
def concat(a, b):
    """Une dos valores como texto ({{ n|concat:' ventas' }})."""
    return f'{a}{b}'
