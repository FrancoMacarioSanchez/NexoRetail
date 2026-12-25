"""Superficies y partes de obra a partir de medidas dichas en una charla.

Funciones puras (sin base de datos). Jarvis solo pasa las medidas: todas las cuentas se hacen acá y en
construccion/calculo.py. Medidas en metros; espesores en centímetros.
"""
import math

from construccion.calculo import TIPOS, _num as num

MAX_ELEMENTOS = 60
ABERTURAS = {  # las mismas medidas habituales que usa el previsualizador: (ancho, alto, altura desde el piso)
    'PUERTA': (0.8, 2.05, 0), 'VENTANA': (1.2, 1.1, 0.9), 'PORTON': (2.4, 2.2, 0), 'VANO': (1.0, 1.0, 0.9),
}
ALTO_HABITUAL = 2.6
NOMBRES = {'MURO': 'Muro', 'REVOQUE': 'Revoque', 'CONTRAPISO': 'Contrapiso', 'HORMIGON': 'Losa de hormigón',
           'PISO': 'Piso', 'PINTURA': 'Pintura'}
HIERRO_LOSA_KG_M3 = 90
TRABAJOS = ('PAREDES', 'REVOQUE_INTERIOR', 'REVOQUE_EXTERIOR', 'CONTRAPISO', 'PISO', 'PINTURA', 'PINTURA_TECHO', 'LOSA')


class ErrorMedidas(ValueError):
    """El texto se le muestra a la persona."""


def fmt(n, dec=2):
    """1234.5 -> 1.234,5 (sin ceros de más)."""
    texto = f'{float(n):,.{dec}f}'
    if '.' in texto:
        texto = texto.rstrip('0').rstrip('.')
    return texto.replace(',', '§').replace('.', ',').replace('§', '.').replace('-', '−')


def _medida(f, nombre, *claves):
    for clave in claves:
        n = num(f.get(clave))
        if n > 0:
            if n > 10000:
                raise ErrorMedidas(f'{fmt(n)} m de {nombre} es demasiado. Revisá la medida (va en metros).')
            return n
    raise ErrorMedidas(f'Me falta {nombre} de {f.get("nombre") or "la superficie"}.')


# ---------------------------------------------------------------- superficies

def calcular_figura(f):
    """{forma, medidas...} -> {nombre, superficie, perimetro, cuenta}. Una sola figura, sin multiplicar por cantidad."""
    forma = str(f.get('forma') or 'RECTANGULO').strip().upper()
    if forma == 'CUADRADO':
        lado = _medida(f, 'el lado', 'lado', 'largo', 'ancho')
        return {'superficie': lado ** 2, 'perimetro': 4 * lado, 'cuenta': f'{fmt(lado)} × {fmt(lado)}'}
    if forma == 'TRIANGULO':
        lados = [num(x) for x in f.get('lados') or [] if num(x) > 0] if isinstance(f.get('lados'), list) else []
        if len(lados) == 3:  # con los tres lados (Herón)
            a, b, c = lados
            s = sum(lados) / 2
            interior = s * (s - a) * (s - b) * (s - c)
            if interior <= 0:
                raise ErrorMedidas(f'Con lados de {fmt(a)}, {fmt(b)} y {fmt(c)} m no se forma un triángulo.')
            return {'superficie': math.sqrt(interior), 'perimetro': 2 * s, 'cuenta': f'lados {fmt(a)}, {fmt(b)} y {fmt(c)}'}
        base, altura = _medida(f, 'la base', 'base', 'largo'), _medida(f, 'la altura', 'altura', 'alto', 'ancho')
        return {'superficie': base * altura / 2, 'perimetro': None, 'cuenta': f'{fmt(base)} × {fmt(altura)} ÷ 2'}
    if forma == 'CIRCULO':
        radio = num(f.get('radio')) or _medida(f, 'el diámetro', 'diametro', 'largo') / 2
        return {'superficie': math.pi * radio ** 2, 'perimetro': 2 * math.pi * radio, 'cuenta': f'círculo de {fmt(radio * 2)} de diámetro'}
    if forma == 'TRAPECIO':
        mayor, menor = _medida(f, 'la base mayor', 'base_mayor', 'largo'), _medida(f, 'la base menor', 'base_menor', 'ancho')
        altura = _medida(f, 'la altura', 'altura', 'alto')
        return {'superficie': (mayor + menor) / 2 * altura, 'perimetro': None, 'cuenta': f'({fmt(mayor)} + {fmt(menor)}) ÷ 2 × {fmt(altura)}'}
    if forma == 'ELE':
        largo, ancho = _medida(f, 'el largo total', 'largo'), _medida(f, 'el ancho total', 'ancho')
        q_largo, q_ancho = _medida(f, 'el largo del recorte', 'recorte_largo'), _medida(f, 'el ancho del recorte', 'recorte_ancho')
        if q_largo >= largo or q_ancho >= ancho:
            raise ErrorMedidas('El recorte de la L no puede ser más grande que el total.')
        return {'superficie': largo * ancho - q_largo * q_ancho, 'perimetro': 2 * (largo + ancho),
                'cuenta': f'{fmt(largo)} × {fmt(ancho)} − {fmt(q_largo)} × {fmt(q_ancho)}'}
    if forma == 'PAREDES':  # las cuatro paredes de un ambiente
        largo, ancho = _medida(f, 'el largo', 'largo'), _medida(f, 'el ancho', 'ancho')
        alto = _medida({**f, 'alto': num(f.get('alto')) or ALTO_HABITUAL}, 'el alto', 'alto')
        return {'superficie': 2 * (largo + ancho) * alto, 'perimetro': 2 * (largo + ancho),
                'cuenta': f'({fmt(largo)} + {fmt(ancho)}) × 2 × {fmt(alto)}'}
    if num(f.get('superficie_m2')) > 0:
        return {'superficie': _medida(f, 'la superficie', 'superficie_m2'), 'perimetro': None, 'cuenta': 'superficie dada'}
    largo, ancho = _medida(f, 'el largo', 'largo', 'base'), _medida(f, 'el ancho', 'ancho', 'alto', 'altura')
    return {'superficie': largo * ancho, 'perimetro': 2 * (largo + ancho), 'cuenta': f'{fmt(largo)} × {fmt(ancho)}'}


def calcular_superficies(figuras):
    """Suma (o resta) varias figuras. Devuelve {filas, total, volumen}."""
    if not isinstance(figuras, list) or not figuras:
        raise ErrorMedidas('Pasame las medidas, por ejemplo: 4 x 3,5.')
    if len(figuras) > MAX_ELEMENTOS:
        raise ErrorMedidas(f'Puedo calcular hasta {MAX_ELEMENTOS} superficies juntas.')
    filas, total, volumen = [], 0.0, 0.0
    for i, f in enumerate(figuras, start=1):
        if not isinstance(f, dict):
            continue
        r = calcular_figura(f)
        cantidad = int(num(f.get('cantidad'), 1, 1, 10000))
        signo = -1 if f.get('restar') in (True, 'true', 1, '1') else 1
        superficie = r['superficie'] * cantidad * signo
        espesor = num(f.get('espesor_cm'), 0, 0, 1000)
        vol = superficie * espesor / 100
        total += superficie
        volumen += vol
        filas.append({
            'nombre': str(f.get('nombre') or f'Superficie {i}')[:80], 'cuenta': r['cuenta'] + (f' × {cantidad}' if cantidad > 1 else ''),
            'superficie': superficie, 'perimetro': r['perimetro'], 'espesor_cm': espesor, 'volumen': vol,
        })
    if not filas:
        raise ErrorMedidas('No entendí las medidas. Probá así: 4 x 3,5.')
    if total < 0:
        raise ErrorMedidas('Lo que se descuenta es más grande que la superficie. Revisá las medidas.')
    return {'filas': filas, 'total': total, 'volumen': volumen}


# ---------------------------------------------------------------- partes de obra

def _aberturas(lista, largo, alto):
    """Reparte puertas y ventanas a lo largo de la pared, sin que se pisen. Devuelve (aberturas, aviso)."""
    piezas = []
    for a in lista if isinstance(lista, list) else []:
        if not isinstance(a, dict):
            continue
        tipo = str(a.get('tipo') or 'VANO').strip().upper()
        ancho, alto_ab, piso = ABERTURAS.get(tipo, ABERTURAS['VANO'])
        pieza = {'tipo': tipo if tipo in ABERTURAS else 'VANO', 'ancho': num(a.get('ancho')) or ancho,
                 'alto': num(a.get('alto')) or alto_ab, 'y': piso}
        pieza['y'] = round(max(min(piso, alto - pieza['alto']), 0), 2)
        piezas += [dict(pieza) for _ in range(int(num(a.get('cantidad'), 1, 1, 50)))]
    piezas = piezas[:50]  # tope de calculo.normalizar_aberturas
    ocupado = sum(p['ancho'] for p in piezas)
    if piezas and (ocupado > largo or any(p['alto'] > alto for p in piezas)):
        return [], 'Las puertas y ventanas no entran en la pared: no las desconté. Revisá las medidas.'
    hueco, x = (largo - ocupado) / (len(piezas) + 1), 0.0
    for i, p in enumerate(piezas):
        x += hueco
        p.update(id=f'j{i}', x=round(x, 3))
        x += p['ancho']
    return piezas, ''


def _horizontal(e, nombre):
    """(largo, ancho) de una losa, piso o contrapiso. Si no es un rectángulo, el cuadrado de igual superficie."""
    forma = str(e.get('forma') or 'RECTANGULO').upper()
    if forma == 'RECTANGULO' and num(e.get('largo')) > 0 and num(e.get('ancho') or e.get('alto')) > 0:
        return _medida(e, 'el largo', 'largo'), _medida(e, 'el ancho', 'ancho', 'alto')
    lado = round(math.sqrt(calcular_figura({**e, 'nombre': nombre})['superficie']), 5)
    return lado, lado


class Armador:
    """Pasa ambientes y partes sueltas a los elementos que entiende el previsualizador."""

    def __init__(self, elegidos):
        self.elegidos = elegidos  # rol -> producto_id
        self.elementos, self.avisos = [], []

    def _sumar(self, tipo, nombre, **datos):
        if len(self.elementos) >= MAX_ELEMENTOS:
            raise ErrorMedidas(f'Puedo calcular hasta {MAX_ELEMENTOS} partes de obra juntas.')
        self.elementos.append({'id': f'jv{len(self.elementos) + 1}', 'tipo': tipo, 'nombre': nombre[:80], **datos})

    def pared(self, tipo, nombre, largo, alto, aberturas, e):
        lista, aviso = _aberturas(aberturas, largo, alto)
        if aviso:
            self.avisos.append(f'{nombre}: {aviso}')
        base = {'largo': round(largo, 4), 'alto': round(alto, 4), 'aberturas': lista}
        if tipo == 'MURO':
            doble = str(e.get('aparejo') or '').lower() == 'tizon'
            self._sumar(tipo, nombre, **base, ladrillo_id=self.elegidos.get('LADRILLO', ''), aparejo='tizon' if doble else 'soga',
                        junta_cm=num(e.get('junta_cm')) or 1.5, desperdicio=num(e.get('desperdicio'), 5, 0, 100))
        elif tipo == 'REVOQUE':
            fino = e.get('fino') not in (False, 'false', 0, '0')
            self._sumar(tipo, nombre, **base, caras=str(int(num(e.get('caras'), 1, 1, 2))), fino=fino, grueso_cm=num(e.get('grueso_cm')) or 2,
                        fino_cm=0.5, desperdicio=num(e.get('desperdicio'), 10, 0, 100))
        else:
            self._sumar('PINTURA', nombre, **base, manos=int(num(e.get('manos'), 2, 1, 5)), color='#a5b4fc',
                        pintura_id=self.elegidos.get('PINTURA', ''), desperdicio=num(e.get('desperdicio'), 5, 0, 100))

    def piso(self, tipo, nombre, largo, ancho, e):
        base = {'largo': round(largo, 5), 'ancho': round(ancho, 5)}
        if tipo == 'PISO':
            self._sumar(tipo, nombre, **base, ceramico_id=self.elegidos.get('CERAMICO', ''), adhesivo_id=self.elegidos.get('ADHESIVO', ''),
                        pastina_id=self.elegidos.get('PASTINA', ''), colocacion='recta', desperdicio=num(e.get('desperdicio'), 10, 0, 100))
        elif tipo == 'CONTRAPISO':
            self._sumar(tipo, nombre, **base, espesor_cm=num(e.get('espesor_cm')) or 10, desperdicio=num(e.get('desperdicio'), 5, 0, 100))
        else:
            hierro = num(e.get('hierro_kg_m3')) or (HIERRO_LOSA_KG_M3 if e.get('con_hierro') in (True, 'true', 1, '1') else 0)
            self._sumar('HORMIGON', nombre, **base, espesor_cm=num(e.get('espesor_cm')) or 12, hierro_kg_m3=hierro,
                        hierro_id=self.elegidos.get('HIERRO', ''), desperdicio=num(e.get('desperdicio'), 5, 0, 100))

    def ambiente(self, a):
        nombre = str(a.get('nombre') or 'Ambiente')[:50]
        largo, ancho = _medida({**a, 'nombre': nombre}, 'el largo', 'largo'), _medida({**a, 'nombre': nombre}, 'el ancho', 'ancho')
        alto = num(a.get('alto')) or ALTO_HABITUAL
        perimetro, aberturas = 2 * (largo + ancho), a.get('aberturas')
        trabajos = [str(t).strip().upper() for t in a.get('trabajos') or []] if isinstance(a.get('trabajos'), list) else []
        desconocidos = [t for t in trabajos if t not in TRABAJOS]
        if desconocidos or not trabajos:
            raise ErrorMedidas(f'¿Qué querés hacer en {nombre}? Puedo calcular paredes, revoque, contrapiso, piso, pintura y losa.')
        if 'PAREDES' in trabajos:
            self.pared('MURO', f'{nombre}: paredes', perimetro, alto, aberturas, a)
        dentro, fuera = 'REVOQUE_INTERIOR' in trabajos, 'REVOQUE_EXTERIOR' in trabajos
        if dentro or fuera:
            lado = '' if dentro and fuera else (' interior' if dentro else ' exterior')
            self.pared('REVOQUE', f'{nombre}: revoque{lado}', perimetro, alto, aberturas, {**a, 'caras': 2 if dentro and fuera else 1})
        if 'CONTRAPISO' in trabajos:
            self.piso('CONTRAPISO', f'{nombre}: contrapiso', largo, ancho, {'espesor_cm': a.get('contrapiso_cm')})
        if 'PISO' in trabajos:
            self.piso('PISO', f'{nombre}: piso', largo, ancho, {})
        if 'PINTURA' in trabajos:
            self.pared('PINTURA', f'{nombre}: pintura', perimetro, alto, aberturas, {'manos': a.get('manos')})
        if 'PINTURA_TECHO' in trabajos:
            self.pared('PINTURA', f'{nombre}: pintura del techo', largo, ancho, [], {'manos': a.get('manos')})
        if 'LOSA' in trabajos:
            self.piso('HORMIGON', f'{nombre}: losa', largo, ancho, {'espesor_cm': a.get('losa_cm'), 'con_hierro': True})

    def parte(self, e):
        tipo = str(e.get('tipo') or '').strip().upper()
        if tipo not in TIPOS:
            raise ErrorMedidas('Puedo calcular muros, revoques, contrapisos, losas, pisos y pintura.')
        nombre = str(e.get('nombre') or NOMBRES[tipo])[:80]
        for _ in range(int(num(e.get('cantidad'), 1, 1, 20))):
            if tipo in ('MURO', 'REVOQUE', 'PINTURA'):
                if num(e.get('superficie_m2')) > 0 and not num(e.get('largo')):
                    alto = num(e.get('alto')) or ALTO_HABITUAL
                    largo = _medida({**e, 'nombre': nombre}, 'la superficie', 'superficie_m2') / alto
                else:
                    largo, alto = _medida({**e, 'nombre': nombre}, 'el largo', 'largo'), num(e.get('alto')) or ALTO_HABITUAL
                self.pared(tipo, nombre, largo, alto, e.get('aberturas'), e)
            else:
                self.piso(tipo, nombre, *_horizontal(e, nombre), e)


def armar_elementos(ambientes, elementos, elegidos):
    """Devuelve (elementos, avisos) listos para construccion.calculo.calcular_proyecto."""
    armador = Armador(elegidos)
    for a in ambientes if isinstance(ambientes, list) else []:
        if isinstance(a, dict):
            armador.ambiente(a)
    for e in elementos if isinstance(elementos, list) else []:
        if isinstance(e, dict):
            armador.parte(e)
    if not armador.elementos:
        raise ErrorMedidas('Contame qué querés hacer y las medidas, por ejemplo: una pared de 6 x 2,60 con una puerta.')
    return armador.elementos, armador.avisos
