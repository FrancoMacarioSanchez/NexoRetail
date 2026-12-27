"""
Importar productos y listas de precios desde Excel o CSV.

Primero se muestra qué va a cambiar y recién después se guarda. Un producto existente se reconoce por SKU,
por código de barras o, si el archivo no trae ninguno de los dos, por nombre exacto. Solo se tocan las
columnas que vienen en el archivo.
"""
import csv
import io
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from openpyxl import Workbook, load_workbook

from core.roles import es_gerencia

from .models import Categoria, Producto

MAX_FILAS = 10000
MAX_BYTES = 8 * 1024 * 1024
CENTAVO = Decimal('0.01')
COLUMNAS = {
    'sku': ('sku', 'codigo', 'cod', 'codigo interno', 'codigo de producto', 'codigo producto', 'articulo', 'cod articulo'),
    'codigo_barras': ('codigo de barras', 'codigo barras', 'cod barras', 'ean', 'barras'),
    'nombre': ('nombre', 'producto', 'descripcion', 'detalle'),
    'costo': ('costo', 'precio de costo', 'precio costo', 'costo unitario'),
    'precio': ('precio', 'precio de venta', 'precio venta', 'precio lista', 'precio de lista', 'precio unitario', 'venta', 'pvp'),
    'alicuota': ('iva', 'alicuota', 'alicuota iva', 'iva %', '% iva'),
    'stock_actual': ('stock', 'stock actual', 'cantidad', 'existencia', 'existencias'),
    'stock_critico': ('stock critico', 'stock minimo', 'minimo'),
    'categoria': ('categoria', 'rubro', 'familia'),
    'unidad_medida': ('unidad', 'unidad de medida', 'medida', 'um'),
}
UNIDADES = {'un': 'UN', 'u': 'UN', 'unidad': 'UN', 'unidades': 'UN', 'kg': 'KG', 'kilo': 'KG', 'kilogramo': 'KG', 'm': 'M',
            'metro': 'M', 'metro lineal': 'M', 'ml': 'M', 'm2': 'M2', 'metro cuadrado': 'M2', 'm3': 'M3', 'metro cubico': 'M3',
            'l': 'L', 'lt': 'L', 'litro': 'L', 'pack': 'PACK', 'bulto': 'PACK', 'caja': 'PACK', 'bol': 'BOL', 'bolsa': 'BOL',
            'pal': 'PAL', 'pallet': 'PAL'}
ALICUOTAS = {Decimal('0'), Decimal('10.5'), Decimal('21'), Decimal('27')}
NUMEROS = ('costo', 'precio', 'stock_actual', 'stock_critico')


class ArchivoInvalido(Exception):
    pass


def _simple(texto):
    texto = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[\s_.:-]+', ' ', texto).strip()


def numero(valor):
    """'1.234,56', '$ 1.500' o 1234.56 -> Decimal. Vacío -> None. Lanza ValueError si no es un número."""
    if valor is None or valor == '':
        return None
    if isinstance(valor, (int, float, Decimal)) and not isinstance(valor, bool):
        n = Decimal(str(valor))
    else:
        t = re.sub(r'[\s$%]|ARS', '', str(valor))
        if not t:
            return None
        if ',' in t and t.rfind(',') > t.rfind('.'):
            t = t.replace('.', '').replace(',', '.')
        elif ',' in t:
            t = t.replace(',', '')
        elif re.fullmatch(r'-?\d{1,3}(\.\d{3})+', t):   # 1.500 es mil quinientos
            t = t.replace('.', '')
        try:
            n = Decimal(t)
        except InvalidOperation:
            raise ValueError(str(valor))
    if not n.is_finite() or abs(n) >= Decimal('1e10'):
        raise ValueError(str(valor))
    return n


def _codigo(valor):
    """Excel guarda los códigos como número: 7790001.0 tiene que quedar 7790001."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor if valor is not None else '').strip()


def leer(archivo):
    """Archivo subido -> (columnas, filas). columnas = {campo: posición}."""
    if archivo.size > MAX_BYTES:
        raise ArchivoInvalido('El archivo pesa más de 8 MB.')
    contenido, nombre = archivo.read(), archivo.name.lower()
    if nombre.endswith('.xlsx'):
        try:
            hoja = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True).worksheets[0]
            tabla = [list(f) for _, f in zip(range(MAX_FILAS + 20), hoja.iter_rows(values_only=True))]
        except Exception as e:
            raise ArchivoInvalido('No pudimos abrir el Excel. Guardalo de nuevo como .xlsx y probá otra vez.') from e
    elif nombre.endswith(('.csv', '.txt')):
        try:
            texto = contenido.decode('utf-8-sig')
        except UnicodeDecodeError:
            texto = contenido.decode('latin-1')
        primera = texto.split('\n', 1)[0]
        separador = max(';\t,', key=primera.count)
        tabla = list(csv.reader(io.StringIO(texto), delimiter=separador))
    else:
        raise ArchivoInvalido('Subí un archivo .xlsx o .csv. Si tenés un .xls, guardalo como .xlsx.')

    sinonimos = {s: campo for campo, lista in COLUMNAS.items() for s in lista}
    for i, fila in enumerate(tabla[:15]):      # la lista puede traer un título arriba
        columnas = {}
        for j, celda in enumerate(fila):
            campo = sinonimos.get(_simple(celda))
            if campo and campo not in columnas:
                columnas[campo] = j
        if len(columnas) >= 2 and ({'sku', 'codigo_barras', 'nombre'} & columnas.keys()):
            filas = [(n, f) for n, f in enumerate(tabla[i + 1:], i + 2) if any(c not in (None, '') for c in f)]
            if len(filas) > MAX_FILAS:
                raise ArchivoInvalido(f'El archivo tiene más de {MAX_FILAS} productos. Dividilo en partes.')
            if not filas:
                raise ArchivoInvalido('El archivo no tiene productos debajo de los títulos.')
            return columnas, filas
    raise ArchivoInvalido('No encontramos los títulos de las columnas. Tiene que haber una fila con, por ejemplo, Código, Nombre y Precio.')


def planificar(columnas, filas, con_iva=False, pisar_stock=False):
    """Devuelve {'cambios': [...], 'errores': [...], 'nuevos', 'actualizados', 'iguales'} sin tocar la base."""
    existentes = list(Producto.objects.select_related('categoria'))
    por_sku = {p.sku.lower(): p for p in existentes if p.sku}
    por_barras = {p.codigo_barras: p for p in existentes if p.codigo_barras}
    por_nombre = {}
    for p in existentes:
        por_nombre.setdefault(_simple(p.nombre), []).append(p)
    cambios, errores, vistos, iguales = [], [], {}, 0

    for n, fila in filas:
        crudo = {c: (fila[j] if j < len(fila) else None) for c, j in columnas.items()}
        try:
            datos = _datos(crudo)
        except ValueError as e:
            errores.append(f'Fila {n}: {e}')
            continue
        sku, barras, nombre = datos.get('sku'), datos.get('codigo_barras'), datos.get('nombre')
        producto = (por_sku.get(sku.lower()) if sku else None) or (por_barras.get(barras) if barras else None)
        if producto is None and nombre and not sku and not barras:
            parecidos = por_nombre.get(_simple(nombre), [])
            if len(parecidos) > 1:
                errores.append(f'Fila {n}: hay más de un producto llamado «{nombre}». Agregá el código.')
                continue
            producto = parecidos[0] if parecidos else None
        clave = producto.pk if producto else (sku or barras or _simple(nombre)).lower() if (sku or barras or nombre) else None
        if clave is None:
            errores.append(f'Fila {n}: falta el código o el nombre.')
            continue
        if clave in vistos:
            errores.append(f'Fila {n}: el producto está repetido (ya aparece en la fila {vistos[clave]}).')
            continue
        vistos[clave] = n
        if barras and barras in por_barras and por_barras[barras] is not producto:
            errores.append(f'Fila {n}: el código de barras ya es de otro producto.')
            continue
        if con_iva and 'precio' in datos:       # acá los precios se guardan sin IVA
            alicuota = datos.get('alicuota', producto.alicuota if producto else Decimal('21'))
            datos['precio'] = (datos['precio'] / (1 + alicuota / 100)).quantize(CENTAVO, ROUND_HALF_UP)
        if producto is None:
            if not nombre:
                errores.append(f'Fila {n}: es un producto nuevo y no tiene nombre.')
                continue
            cambios.append({'id': None, 'nombre': nombre, 'datos': datos, 'antes': {}})
            continue
        if not pisar_stock:
            datos.pop('stock_actual', None)
        nuevos = {}
        for campo, valor in datos.items():
            actual = (producto.categoria.nombre if producto.categoria else '') if campo == 'categoria' else getattr(producto, campo)
            if isinstance(valor, str) and str(actual or '') == valor or not isinstance(valor, str) and actual == valor:
                continue
            nuevos[campo] = valor
        if nuevos:
            cambios.append({'id': producto.pk, 'nombre': nombre or producto.nombre, 'datos': nuevos,
                            'antes': {'precio': producto.precio, 'costo': producto.costo}})
        else:
            iguales += 1
    return {'cambios': cambios, 'errores': errores, 'iguales': iguales,
            'nuevos': sum(c['id'] is None for c in cambios), 'actualizados': sum(c['id'] is not None for c in cambios)}


def _datos(crudo):
    """Fila -> valores limpios. Una celda vacía no entra: no borra lo que ya había."""
    datos = {}
    for campo, largo in (('sku', 50), ('codigo_barras', 100)):
        if valor := _codigo(crudo.get(campo)):
            if len(valor) > largo:
                raise ValueError(f'el código «{valor[:20]}…» es demasiado largo.')
            datos[campo] = valor
    if nombre := ' '.join(str(crudo.get('nombre') or '').split()):
        datos['nombre'] = nombre[:255]
    if categoria := ' '.join(str(crudo.get('categoria') or '').split()):
        datos['categoria'] = categoria[:100]
    if unidad := _simple(crudo.get('unidad_medida')):
        if unidad not in UNIDADES:
            raise ValueError(f'no conocemos la unidad «{crudo["unidad_medida"]}».')
        datos['unidad_medida'] = UNIDADES[unidad]
    for campo in (*NUMEROS, 'alicuota'):
        try:
            valor = numero(crudo.get(campo))
        except ValueError:
            raise ValueError(f'«{crudo[campo]}» no es un número.')
        if valor is None:
            continue
        if campo in ('costo', 'precio') and valor < 0:
            raise ValueError('hay un precio negativo.')
        if campo == 'alicuota':
            valor = valor * 100 if 0 < valor < 1 else valor      # Excel guarda 21 % como 0,21
            if valor.normalize() not in {a.normalize() for a in ALICUOTAS}:
                raise ValueError(f'el IVA tiene que ser 0, 10,5, 21 o 27 (dice {crudo[campo]}).')
        datos[campo] = valor.quantize(CENTAVO, ROUND_HALF_UP)
    return datos


@transaction.atomic
def aplicar(cambios):
    categorias = {_simple(c.nombre): c for c in Categoria.objects.all()}

    def categoria(nombre):
        clave = _simple(nombre)
        if clave not in categorias:
            categorias[clave] = Categoria.objects.create(nombre=nombre)
        return categorias[clave]

    for c in cambios:
        datos = {k: (Decimal(v) if k in (*NUMEROS, 'alicuota') else v) for k, v in c['datos'].items()}
        if 'categoria' in datos:
            datos['categoria'] = categoria(datos['categoria'])
        if c['id'] is None:
            Producto.objects.create(**datos)
        else:
            Producto.objects.filter(pk=c['id']).update(**datos)


SESION = 'importar_productos'


@login_required
def importar_productos_view(request):
    if not es_gerencia(request.user):
        raise PermissionDenied
    if request.method == 'POST' and 'confirmar' in request.POST:
        cambios = request.session.pop(SESION, None)
        if not cambios:
            messages.error(request, 'La revisión venció. Subí el archivo de nuevo.')
            return redirect('importar_productos')
        try:
            aplicar(cambios)
        except Exception:       # p. ej. otra persona cargó el mismo código mientras tanto
            messages.error(request, 'No se guardó nada: el inventario cambió mientras revisabas. Subí el archivo de nuevo.')
            return redirect('importar_productos')
        messages.success(request, f'Listo: {len(cambios)} productos importados.')
        return redirect('inventario')

    contexto = {}
    if request.method == 'POST':
        archivo = request.FILES.get('archivo')
        try:
            if not archivo:
                raise ArchivoInvalido('Elegí un archivo.')
            columnas, filas = leer(archivo)
            plan = planificar(columnas, filas, con_iva='con_iva' in request.POST, pisar_stock='pisar_stock' in request.POST)
        except ArchivoInvalido as e:
            contexto['error'] = str(e)
        else:
            request.session[SESION] = [
                {'id': c['id'], 'datos': {k: str(v) for k, v in c['datos'].items()}} for c in plan['cambios']]
            contexto = {'plan': plan, 'muestra': plan['cambios'][:50], 'errores': plan['errores'][:50],
                        'faltan': max(0, len(plan['cambios']) - 50)}
    return render(request, 'importar_productos.html', contexto)


@login_required
def plantilla_productos_view(request):
    if not es_gerencia(request.user):
        raise PermissionDenied
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Productos'
    hoja.append(['Código', 'Código de barras', 'Nombre', 'Costo', 'Precio', 'IVA', 'Stock', 'Stock mínimo', 'Categoría', 'Unidad'])
    for letra, ancho in zip('ABCDEFGHIJ', (14, 18, 40, 12, 12, 8, 10, 14, 20, 12)):
        hoja.column_dimensions[letra].width = ancho
    salida = io.BytesIO()
    libro.save(salida)
    r = HttpResponse(salida.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    r['Content-Disposition'] = 'attachment; filename="plantilla-productos.xlsx"'
    return r
