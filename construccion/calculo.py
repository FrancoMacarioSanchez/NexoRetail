"""
Motor de cálculo del Previsualizador de obra.

Funciones puras (sin acceso a la base de datos): reciben los productos y
las mezclas como diccionarios y devuelven un dict listo para JSON. Así se
pueden testear sin levantar tenants ni Postgres.

Convenciones
------------
* Medidas de obra en metros; espesores y juntas en centímetros.
* Medidas de producto en centímetros (largo × ancho × alto).
* Cada "rol" de material se acumula en una unidad base:
    LADRILLO .................. unidades
    CEMENTO, CAL, HIERRO ...... kg
    ARENA, PIEDRA ............. m³
    CERAMICO, ADHESIVO,
    PASTINA, PINTURA .......... m² a cubrir
  y al final se convierte a unidades de venta con los datos del producto
  (contenido por unidad, peso o rendimiento).
"""

import math


UNIDAD_BASE = {
    'LADRILLO': 'un',
    'CEMENTO': 'kg',
    'CAL': 'kg',
    'HIERRO': 'kg',
    'ARENA': 'm³',
    'PIEDRA': 'm³',
    'CERAMICO': 'm²',
    'ADHESIVO': 'm²',
    'PASTINA': 'm²',
    'PINTURA': 'm²',
}

NOMBRE_ROL = {
    'LADRILLO': 'Ladrillos',
    'CEMENTO': 'Cemento',
    'CAL': 'Cal',
    'HIERRO': 'Hierro',
    'ARENA': 'Arena',
    'PIEDRA': 'Piedra / cascote',
    'CERAMICO': 'Cerámicos',
    'ADHESIVO': 'Pegamento',
    'PASTINA': 'Pastina',
    'PINTURA': 'Pintura',
}

# Rol -> unidad de medida del producto que permite vender fraccionado
UNIDAD_FRACCIONABLE = {
    'CEMENTO': 'KG',
    'CAL': 'KG',
    'HIERRO': 'KG',
    'ARENA': 'M3',
    'PIEDRA': 'M3',
    'CERAMICO': 'M2',
}

TIPOS = ('MURO', 'REVOQUE', 'CONTRAPISO', 'HORMIGON', 'PISO', 'PINTURA')


class ErrorCalculo(ValueError):
    pass


# ---------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------

def _num(valor, defecto=0.0, minimo=0.0, maximo=None):
    """Convierte a float tolerando '', None y coma decimal."""
    if valor is None or valor == '':
        n = defecto
    else:
        try:
            n = float(str(valor).replace(',', '.'))
        except (TypeError, ValueError):
            n = defecto
    if math.isnan(n) or math.isinf(n):
        n = defecto
    if minimo is not None and n < minimo:
        n = minimo
    if maximo is not None and n > maximo:
        n = maximo
    return n


def _id(valor):
    try:
        return int(valor) if valor not in (None, '') else None
    except (TypeError, ValueError):
        return None


def _r(n, dec=3):
    return round(n + 0.0, dec)


class _Acumulador:
    """Suma cantidades por (rol, producto)."""

    def __init__(self):
        self.items = {}

    def sumar(self, rol, producto_id, cantidad):
        if cantidad <= 0:
            return
        clave = (rol, producto_id)
        self.items[clave] = self.items.get(clave, 0.0) + cantidad


# ---------------------------------------------------------------------
# Aberturas (puertas, ventanas, portones)
# ---------------------------------------------------------------------

TIPOS_ABERTURA = ('PUERTA', 'VENTANA', 'PORTON', 'VANO')


def normalizar_aberturas(lista, largo, alto):
    """
    Recorta cada abertura al muro y descarta las que quedan afuera.
    Cada abertura: {tipo, ancho, alto, x, y} en metros; x desde el borde
    izquierdo y y desde el piso hasta el borde inferior (antepecho).
    """
    salida = []
    for a in lista[:50]:
        if not isinstance(a, dict):
            continue
        x0 = _num(a.get('x'), 0, 0, largo)
        y0 = _num(a.get('y'), 0, 0, alto)
        x1 = min(x0 + _num(a.get('ancho'), 0, 0), largo)
        y1 = min(y0 + _num(a.get('alto'), 0, 0), alto)
        if x1 - x0 <= 0 or y1 - y0 <= 0:
            continue
        tipo = str(a.get('tipo') or 'VANO').upper()
        salida.append({'tipo': tipo if tipo in TIPOS_ABERTURA else 'VANO',
                       'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1})
    return salida


def area_aberturas(huecos):
    """Área de la unión de rectángulos (si dos aberturas se pisan, no se descuenta dos veces)."""
    if not huecos:
        return 0.0
    xs = sorted({h['x0'] for h in huecos} | {h['x1'] for h in huecos})
    total = 0.0
    for xa, xb in zip(xs, xs[1:]):
        if xb <= xa:
            continue
        tramos = sorted((h['y0'], h['y1']) for h in huecos if h['x0'] <= xa and h['x1'] >= xb)
        cubierto, fin = 0.0, None
        for ya, yb in tramos:
            if fin is None or ya > fin:
                cubierto += yb - ya
                fin = yb
            elif yb > fin:
                cubierto += yb - fin
                fin = yb
        total += cubierto * (xb - xa)
    return total


# ---------------------------------------------------------------------
# Cálculos por elemento
# ---------------------------------------------------------------------

def ladrillos_por_m2(largo_cm, ancho_cm, alto_cm, junta_cm=1.5, aparejo='soga'):
    """
    Devuelve (ladrillos por m², espesor del muro en cm, mortero m³ por m²).

    De soga: se ve la cara largo × alto y el muro tiene el ancho del ladrillo.
    De tizón: se ve la cara ancho × alto y el muro tiene el largo del ladrillo.
    El mortero es el volumen del muro menos el volumen de los ladrillos.
    """
    if min(largo_cm, ancho_cm, alto_cm) <= 0:
        raise ErrorCalculo('El ladrillo no tiene cargadas sus medidas (largo, ancho y alto).')
    if aparejo == 'tizon':
        cara, espesor = (ancho_cm + junta_cm) * (alto_cm + junta_cm), largo_cm
    else:
        cara, espesor = (largo_cm + junta_cm) * (alto_cm + junta_cm), ancho_cm
    por_m2 = 10000.0 / cara
    vol_ladrillo = largo_cm * ancho_cm * alto_cm / 1e6
    mortero = max(espesor / 100.0 - por_m2 * vol_ladrillo, 0.0)
    return por_m2, espesor, mortero


def _aplicar_mezcla(acc, mezcla, volumen_m3, basicos, origen, materiales, faltantes):
    """Descompone un volumen de mezcla en cemento, cal, arena y piedra."""
    if not mezcla or volumen_m3 <= 0:
        return
    componentes = (
        ('CEMENTO', mezcla.get('cemento_kg_m3', 0)),
        ('CAL', mezcla.get('cal_kg_m3', 0)),
        ('ARENA', mezcla.get('arena_m3_m3', 0)),
        ('PIEDRA', mezcla.get('piedra_m3_m3', 0)),
    )
    for rol, coef in componentes:
        cantidad = volumen_m3 * float(coef or 0)
        if cantidad <= 0:
            continue
        producto_id = basicos.get(rol)
        materiales.append({
            'rol': rol,
            'detalle': f'{NOMBRE_ROL[rol]} ({origen})',
            'cantidad': _r(cantidad),
            'unidad': UNIDAD_BASE[rol],
        })
        if producto_id:
            acc.sumar(rol, producto_id, cantidad)
        else:
            faltantes.append((rol, cantidad))


def _mezcla(mezclas, mezcla_id, uso):
    """Busca la mezcla elegida o la primera activa de ese uso."""
    mid = _id(mezcla_id)
    if mid and mid in mezclas:
        return mezclas[mid]
    for m in mezclas.values():
        if m.get('uso') == uso:
            return m
    return None


def _calcular_elemento(el, productos, mezclas, basicos, acc):
    tipo = (el.get('tipo') or '').upper()
    if tipo not in TIPOS:
        raise ErrorCalculo(f'Tipo de elemento desconocido: {tipo or "(vacío)"}')

    desperdicio = _num(el.get('desperdicio'), 5, 0, 100) / 100.0
    factor = 1.0 + desperdicio
    metricas, materiales, advertencias, faltantes = {}, [], [], []

    def producto(clave, rol):
        pid = _id(el.get(clave))
        if not pid:
            return None, None
        p = productos.get(pid)
        if not p:
            advertencias.append(f'El producto elegido para {NOMBRE_ROL[rol].lower()} ya no existe.')
            return None, None
        return pid, p

    def directo(rol, pid, cantidad, detalle):
        """Material que se compra tal cual (ladrillos, cerámicos, pintura...)."""
        if cantidad <= 0:
            return
        materiales.append({'rol': rol, 'detalle': detalle,
                           'cantidad': _r(cantidad), 'unidad': UNIDAD_BASE[rol]})
        if pid:
            acc.sumar(rol, pid, cantidad)
        else:
            faltantes.append((rol, cantidad))

    if tipo in ('MURO', 'REVOQUE', 'PINTURA'):
        largo = _num(el.get('largo'), 0, 0, 1000)
        alto = _num(el.get('alto'), 0, 0, 100)
        bruta = largo * alto
        crudo = el.get('aberturas')
        if isinstance(crudo, list):
            huecos = normalizar_aberturas(crudo, largo, alto)
            aberturas = area_aberturas(huecos)
            metricas['aberturas'] = len(huecos)
            fuera = len([a for a in crudo if isinstance(a, dict)]) - len(huecos)
            if fuera > 0:
                advertencias.append(f'{fuera} abertura(s) quedaron fuera del muro y no se descontaron.')
        else:
            aberturas = _num(crudo, 0, 0)
            if aberturas > bruta:
                advertencias.append('Las aberturas superan la superficie del muro; se tomaron como 0 m² netos.')
        metricas['aberturas_m2'] = _r(min(aberturas, bruta), 2)
        area = max(bruta - aberturas, 0.0)
        metricas['superficie_m2'] = _r(area, 2)
    else:
        largo = _num(el.get('largo'), 0, 0, 1000)
        ancho = _num(el.get('ancho'), 0, 0, 1000)
        area = largo * ancho
        metricas['superficie_m2'] = _r(area, 2)

    if area <= 0:
        advertencias.append('Cargá las medidas para calcular.')

    # ---------------- MURO ----------------
    if tipo == 'MURO':
        pid, lad = producto('ladrillo_id', 'LADRILLO')
        junta = _num(el.get('junta_cm'), 1.5, 0, 5)
        aparejo = 'tizon' if el.get('aparejo') == 'tizon' else 'soga'
        if not lad:
            advertencias.append('Elegí el ladrillo para calcular el muro.')
        else:
            try:
                por_m2, espesor, mortero_m2 = ladrillos_por_m2(
                    _num(lad.get('largo_cm')), _num(lad.get('ancho_cm')),
                    _num(lad.get('alto_cm')), junta, aparejo)
            except ErrorCalculo as e:
                advertencias.append(f'{lad.get("nombre")}: {e}')
            else:
                metricas.update({
                    'ladrillos_por_m2': _r(por_m2, 2),
                    'espesor_cm': _r(espesor, 1),
                    'mortero_m3': _r(area * mortero_m2 * factor),
                    'volumen_m3': _r(area * espesor / 100.0),
                })
                directo('LADRILLO', pid, area * por_m2 * factor, lad.get('nombre'))
                mezcla = _mezcla(mezclas, el.get('mezcla_id'), 'MAMPOSTERIA')
                if not mezcla:
                    advertencias.append('No hay mezclas de asiento cargadas.')
                _aplicar_mezcla(acc, mezcla, area * mortero_m2 * factor, basicos,
                                'asiento', materiales, faltantes)

    # ---------------- REVOQUE ----------------
    elif tipo == 'REVOQUE':
        caras = int(_num(el.get('caras'), 1, 1, 2))
        area *= caras
        metricas['superficie_m2'] = _r(area, 2)
        grueso = _num(el.get('grueso_cm'), 2, 0, 10)
        vol_g = area * grueso / 100.0 * factor
        _aplicar_mezcla(acc, _mezcla(mezclas, el.get('mezcla_id'), 'REVOQUE_GRUESO'),
                        vol_g, basicos, 'revoque grueso', materiales, faltantes)
        vol_f = 0.0
        if el.get('fino', True) not in (False, 'false', '0', 0):
            fino = _num(el.get('fino_cm'), 0.5, 0, 3)
            vol_f = area * fino / 100.0 * factor
            _aplicar_mezcla(acc, _mezcla(mezclas, el.get('mezcla_fino_id'), 'REVOQUE_FINO'),
                            vol_f, basicos, 'revoque fino', materiales, faltantes)
        metricas['mortero_m3'] = _r(vol_g + vol_f)

    # ---------------- CONTRAPISO / HORMIGON ----------------
    elif tipo in ('CONTRAPISO', 'HORMIGON'):
        espesor = _num(el.get('espesor_cm'), 10 if tipo == 'CONTRAPISO' else 12, 0, 200)
        volumen = area * espesor / 100.0
        metricas['volumen_m3'] = _r(volumen)
        metricas['espesor_cm'] = _r(espesor, 1)
        uso = 'CONTRAPISO' if tipo == 'CONTRAPISO' else 'HORMIGON'
        mezcla = _mezcla(mezclas, el.get('mezcla_id'), uso)
        if not mezcla:
            advertencias.append('No hay mezclas cargadas para este uso.')
        _aplicar_mezcla(acc, mezcla, volumen * factor, basicos,
                        'contrapiso' if tipo == 'CONTRAPISO' else 'hormigón',
                        materiales, faltantes)
        if tipo == 'HORMIGON':
            cuantia = _num(el.get('hierro_kg_m3'), 0, 0, 300)
            if cuantia > 0:
                pid, hierro = producto('hierro_id', 'HIERRO')
                directo('HIERRO', pid, volumen * cuantia * factor,
                        hierro.get('nombre') if hierro else 'Hierro')

    # ---------------- PISO ----------------
    elif tipo == 'PISO':
        pid, cer = producto('ceramico_id', 'CERAMICO')
        directo('CERAMICO', pid, area * factor, cer.get('nombre') if cer else 'Cerámicos')
        pid, adh = producto('adhesivo_id', 'ADHESIVO')
        if pid:
            directo('ADHESIVO', pid, area * factor, adh.get('nombre'))
        pid, pas = producto('pastina_id', 'PASTINA')
        if pid:
            directo('PASTINA', pid, area * factor, pas.get('nombre'))

    # ---------------- PINTURA ----------------
    elif tipo == 'PINTURA':
        manos = int(_num(el.get('manos'), 2, 1, 5))
        metricas['superficie_pintada_m2'] = _r(area * manos, 2)
        pid, pin = producto('pintura_id', 'PINTURA')
        directo('PINTURA', pid, area * manos * factor, pin.get('nombre') if pin else 'Pintura')

    # Faltantes agrupados por rol (material sin producto elegido)
    agrupados = {}
    for rol, cant in faltantes:
        agrupados[rol] = agrupados.get(rol, 0.0) + cant
    for rol, cant in agrupados.items():
        advertencias.append(
            f'Falta elegir producto para {NOMBRE_ROL[rol].lower()} '
            f'({_r(cant, 2)} {UNIDAD_BASE[rol]}).')

    return {
        'id': el.get('id'),
        'tipo': tipo,
        'nombre': el.get('nombre') or tipo.title(),
        'metricas': metricas,
        'materiales': materiales,
        'advertencias': advertencias,
    }


# ---------------------------------------------------------------------
# Conversión a unidades de venta
# ---------------------------------------------------------------------

def a_unidades_de_venta(rol, producto, cantidad_base):
    """
    Convierte la cantidad en unidad base a unidades de venta del producto.
    Devuelve (unidades, fraccionable, advertencia | None).
    """
    unidad = (producto.get('unidad_medida') or '').upper()

    if rol == 'LADRILLO':
        return math.ceil(cantidad_base - 1e-9), False, None

    if rol in ('CEMENTO', 'CAL', 'ARENA', 'PIEDRA'):
        factor = _num(producto.get('contenido_por_unidad'))
    elif rol == 'HIERRO':
        factor = _num(producto.get('peso_kg')) or _num(producto.get('contenido_por_unidad'))
    else:  # CERAMICO, ADHESIVO, PASTINA, PINTURA
        factor = _num(producto.get('rendimiento_m2'))

    if factor > 0:
        return math.ceil(cantidad_base / factor - 1e-9), False, None

    if UNIDAD_FRACCIONABLE.get(rol) == unidad:
        return _r(math.ceil(cantidad_base * 100 - 1e-9) / 100.0, 2), True, None

    campo = {
        'CEMENTO': 'el contenido (kg por bolsa)',
        'CAL': 'el contenido (kg por bolsa)',
        'ARENA': 'el contenido (m³ por unidad)',
        'PIEDRA': 'el contenido (m³ por unidad)',
        'HIERRO': 'el peso por barra (kg)',
    }.get(rol, 'el rendimiento (m² por unidad)')
    return None, False, f'{producto.get("nombre")}: cargale {campo} para poder calcular las unidades.'


# ---------------------------------------------------------------------
# Punto de entrada
# ---------------------------------------------------------------------

def calcular_proyecto(datos, productos, mezclas):
    """
    datos = {
        'basicos': {'CEMENTO': id, 'CAL': id, 'ARENA': id, 'PIEDRA': id},
        'elementos': [ {...}, ... ],
    }
    productos = {id: {nombre, precio, alicuota, unidad_medida, stock_actual,
                      largo_cm, ancho_cm, alto_cm, peso_kg,
                      contenido_por_unidad, rendimiento_m2, rol_construccion}}
    mezclas = {id: {nombre, uso, cemento_kg_m3, cal_kg_m3, arena_m3_m3, piedra_m3_m3}}
    """
    basicos_raw = datos.get('basicos') or {}
    basicos = {}
    for rol in ('CEMENTO', 'CAL', 'ARENA', 'PIEDRA'):
        pid = _id(basicos_raw.get(rol))
        if pid and pid in productos:
            basicos[rol] = pid

    elementos_in = datos.get('elementos') or []
    if len(elementos_in) > 100:
        raise ErrorCalculo('Máximo 100 elementos por proyecto.')

    acc = _Acumulador()
    elementos = [
        _calcular_elemento(el or {}, productos, mezclas, basicos, acc)
        for el in elementos_in
    ]

    materiales, advertencias = [], []
    neto = iva = 0.0
    orden = list(UNIDAD_BASE)
    for (rol, pid), cantidad in sorted(acc.items.items(), key=lambda kv: (orden.index(kv[0][0]), kv[0][1])):
        p = productos[pid]
        unidades, fraccionable, adv = a_unidades_de_venta(rol, p, cantidad)
        if adv:
            advertencias.append(adv)
        precio = _num(p.get('precio'))
        alicuota = _num(p.get('alicuota'))
        subtotal = (unidades or 0) * precio
        iva_item = subtotal * alicuota / 100.0
        neto += subtotal
        iva += iva_item
        stock = _num(p.get('stock_actual'), 0, None)
        materiales.append({
            'producto_id': pid,
            'nombre': p.get('nombre'),
            'rol': rol,
            'rol_nombre': NOMBRE_ROL[rol],
            'cantidad_necesaria': _r(cantidad),
            'unidad_base': UNIDAD_BASE[rol],
            'unidades': unidades,
            'fraccionable': fraccionable,
            'unidad_venta': p.get('unidad_medida'),
            'precio': _r(precio, 2),
            'alicuota': _r(alicuota, 2),
            'subtotal': _r(subtotal, 2),
            'subtotal_con_iva': _r(subtotal + iva_item, 2),
            'stock': _r(stock, 2),
            'stock_suficiente': unidades is not None and stock >= unidades,
        })

    return {
        'elementos': elementos,
        'materiales': materiales,
        'advertencias': advertencias,
        'totales': {'neto': _r(neto, 2), 'iva': _r(iva, 2), 'total': _r(neto + iva, 2)},
    }
