"""Encuentra productos y personas por cómo los nombra la gente: «hueco del 12», «cemento x 50», «HIERRO 8MM».

Sin IA y sin extensiones de PostgreSQL: compara palabras normalizadas contra el catálogo del corralón.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import get_close_matches

from productos.models import Producto

from .models import NombreAprendido

VACIAS = {'de', 'del', 'la', 'el', 'los', 'las', 'para', 'con', 'por', 'un', 'una', 'x', 'y', 'en', 'a', 'al', 'cm', 'mm'}
# Solo palabras que en un corralón significan lo mismo.
SINONIMOS = {
    'kgs': 'kg', 'kilo': 'kg', 'kilos': 'kg', 'lt': 'l', 'lts': 'l', 'litro': 'l', 'litros': 'l',
    'mts': 'm', 'mt': 'm', 'metro': 'm', 'metros': 'm', 'bolsas': 'bolsa', 'bsa': 'bolsa', 'bs': 'bolsa', 'lad': 'ladrillo',
    'varilla': 'hierro', 'varillas': 'hierro', 'fierro': 'hierro', 'cto': 'cemento', 'port': 'portland',
    'ceramica': 'ceramico', 'porcelanico': 'porcelanato', 'hgon': 'hormigon',
}
ENVASES = {'bolsa', 'caja', 'lata', 'balde', 'unidad', 'un', 'pack', 'pallet', 'barra', 'tira', 'rollo', 'paquete'}  # cómo viene, no qué es
MINIMO = 0.5      # menos que esto: no es el producto
SEGURO = 0.8      # desde acá no hace falta preguntar


def normalizar(texto):
    texto = unicodedata.normalize('NFD', str(texto or '').lower())
    texto = ''.join(c for c in texto if unicodedata.category(c) != 'Mn')
    texto = re.sub(r'(?<=\d)[.,](?=\d)', '_', texto)          # 2,5 y 2.5 son lo mismo y no se parten
    texto = re.sub(r'(?<=\d)\s*[x*/]\s*(?=\d)', ' ', texto)   # 12x18x33
    texto = re.sub(r'(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)', ' ', texto)  # 50kg, 8mm
    return re.sub(r'[^a-z0-9_]+', ' ', texto).strip()


def _raiz(palabra):
    """Singular aproximado: ladrillos -> ladrillo, porcelanatos -> porcelanato, cales -> cal."""
    if len(palabra) > 4 and palabra.endswith('es') and palabra[-3] not in 'aeiou':
        return palabra[:-2]
    if len(palabra) > 3 and palabra.endswith('s'):
        return palabra[:-1]
    return palabra


def palabras(texto):
    salida = []
    for p in normalizar(texto).split():
        p = SINONIMOS.get(p, p)
        if p not in VACIAS:
            salida.append(_raiz(p) if p.isalpha() else re.sub(r'_0+$', '', p))
    return salida


@dataclass
class Resultado:
    texto: str
    producto: Producto | None = None
    puntaje: float = 0.0
    seguro: bool = False
    opciones: list = field(default_factory=list)  # [Producto], el elegido primero


class Buscador:
    """Se arma una vez por pedido y sirve para todos los renglones."""

    def __init__(self):
        self.productos = {}
        self.indice = {}      # palabra -> {producto_id}
        self.codigos = {}     # sku / código de barras -> producto_id
        self.tokens = {}
        self.primera = {}     # producto_id -> primera palabra: dice qué es
        for pid, nombre, sku, barras in Producto.objects.values_list('id', 'nombre', 'sku', 'codigo_barras').iterator():
            en_orden = palabras(nombre)
            tokens = set(en_orden)
            self.tokens[pid], self.primera[pid] = tokens, en_orden[0] if en_orden else ''
            for t in tokens:
                self.indice.setdefault(t, set()).add(pid)
            for codigo in (sku, barras):
                if codigo:
                    self.codigos[codigo.strip().lower()] = pid
        self.vocabulario = [t for t in self.indice if t.isalpha() and len(t) > 3]

    def _coincidencias(self, palabra):
        """{producto_id: cuánto se parece alguna de sus palabras a esta}."""
        salida = dict.fromkeys(self.indice.get(palabra, ()), 1.0)
        if not palabra.isalpha() or len(palabra) < 3:
            return salida
        for otra in self.vocabulario:  # «porcel» o «porcelanatos»
            if otra != palabra and (otra.startswith(palabra) or (len(otra) > 4 and palabra.startswith(otra))):
                for pid in self.indice[otra]:
                    salida[pid] = max(salida.get(pid, 0), 0.8)
        if not salida and len(palabra) > 4:  # errores de tipeo
            for otra in get_close_matches(palabra, self.vocabulario, n=3, cutoff=0.8):
                for pid in self.indice[otra]:
                    salida[pid] = max(salida.get(pid, 0), 0.65)
        return salida

    def _puntuar(self, texto):
        """([(puntaje, producto_id)], ¿entendí todas las palabras?). El mejor primero."""
        buscadas = list(dict.fromkeys(palabras(texto)))
        coincidencias = {b: self._coincidencias(b) for b in buscadas}
        dicen_que = [b for b in buscadas if b.isalpha() and b not in ENVASES]
        # Las palabras dicen qué es; los números, cuál de todos. La que más pesa es la primera que está en el catálogo,
        # y lo que no figura en ningún producto (una marca, por ejemplo) casi no resta, pero deja la duda.
        principal = next((b for b in dicen_que if coincidencias[b]), None)
        if dicen_que and not principal:
            return [], False
        pesos = {}
        for b in buscadas:
            if b == principal:
                pesos[b] = 1.6
            elif not coincidencias[b]:
                pesos[b] = 0 if b in ENVASES else 0.4
            else:
                pesos[b] = 1.0 if b in dicen_que else (0.8 if not b.isalpha() else 0.5)
        total, puntos = sum(pesos.values()), {}
        for b in buscadas:
            for pid, parecido in coincidencias[b].items():
                if principal is None or pid in coincidencias[principal]:
                    puntos[pid] = puntos.get(pid, 0) + pesos[b] * parecido
        filas = []
        for pid, n in puntos.items():
            sobran = 0.01 * len(self.tokens[pid] - set(buscadas))  # a igual puntaje, el nombre con menos palabras de más
            otra_cosa = 0.12 if principal and self.primera[pid] in self.indice and self.primera[pid] not in buscadas else 0
            filas.append((n / total - sobran - otra_cosa, pid))    # «porcelanato símil cemento» no es cemento
        filas.sort(key=lambda f: (-f[0], f[1]))
        entendido = all(coincidencias[b] or b in ENVASES for b in buscadas)
        return filas, entendido

    def buscar(self, texto, codigo='', maximo=6):
        texto, codigo = str(texto or '').strip(), str(codigo or '').strip().lower()
        res = Resultado(texto)
        exacto = self.codigos.get(codigo) if codigo else None
        exacto = exacto or self.codigos.get(texto.lower())
        if not exacto and texto:
            aprendido = NombreAprendido.objects.filter(texto=normalizar(texto)[:255]).values_list('producto_id', flat=True).first()
            exacto = aprendido if aprendido in self.tokens else None
        filas, entendido = self._puntuar(texto)
        filas = [f for f in filas if f[0] >= MINIMO][:maximo * 3]
        ids = [pid for _, pid in filas]
        if exacto:
            ids = [exacto] + [i for i in ids if i != exacto]
        if not ids:
            return res
        # Entre los que empatan, primero lo que hay en stock.
        encontrados = Producto.objects.in_bulk(ids)
        if exacto:
            orden = ids
            res.puntaje, res.seguro = 1.0, True
        else:
            puntaje = {pid: n for n, pid in filas}
            orden = sorted(ids, key=lambda i: (-round(puntaje[i], 1), encontrados[i].stock_actual <= 0, -puntaje[i], i))
            res.puntaje = puntaje[orden[0]]
            rival = puntaje[orden[1]] if len(orden) > 1 else 0
            res.seguro = entendido and res.puntaje >= SEGURO and res.puntaje - rival >= 0.1
        res.opciones = [encontrados[i] for i in orden][:maximo]
        res.producto = res.opciones[0]
        return res


def aprender(texto, producto):
    clave = normalizar(texto)[:255]
    if clave and clave != normalizar(producto.nombre)[:255]:
        NombreAprendido.objects.update_or_create(texto=clave, defaults={'producto': producto})


def _parecido(nombre, buscadas):
    propias = palabras(nombre)
    hits = 0.0
    for b in buscadas:
        if b in propias:
            hits += 1
        elif any(len(b) >= 3 and p.startswith(b) for p in propias):
            hits += 0.8
        elif get_close_matches(b, propias, n=1, cutoff=0.82):
            hits += 0.7
    return hits / len(buscadas) if buscadas else 0


def buscar_por_nombre(filas, texto, minimo=0.5):
    """filas = [(objeto, nombre)]. Devuelve los objetos que mejor coinciden, el mejor primero."""
    buscadas = palabras(texto)
    puntuadas = [(_parecido(nombre, buscadas), nombre, obj) for obj, nombre in filas]
    puntuadas = [f for f in puntuadas if f[0] >= minimo]
    puntuadas.sort(key=lambda f: (-f[0], len(f[1])))
    return [obj for _, _, obj in puntuadas]
