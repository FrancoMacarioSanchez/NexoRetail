"""Todo lo que Jarvis sabe hacer en Nexo Retail.

El modelo de IA solo elige una acción de este catálogo y completa sus parámetros; las cuentas, los precios y los
datos salen de acá. Las que modifican algo no lo hacen: arman un borrador que la persona corrige y confirma
(borradores.py). Para sumar una habilidad: escribir la función y agregarla a ACCIONES.
"""
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable

from django.db.models import Count, F, Max, Q, Sum
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date

from compras import servicios as compras
from compras.models import Compra
from construccion.calculo import NOMBRE_ROL, ErrorCalculo, calcular_proyecto
from construccion.views import _mezclas, _productos_obra
from core.roles import pantallas, puede_accion
from productos.models import Producto, Proveedor
from sales.models import DetalleVenta, Envio, Presupuesto, Venta

from . import borradores
from .borradores import FINAL, NUEVO, fila, fila_producto
from .buscador import Buscador, Resultado, buscar_por_nombre, normalizar, palabras
from .comun import (ErrorPedido, boton, buscar_clientes, buscar_proveedor, con_iva, convertir_cantidad, cuantos, decimal, enlace, entero,
                    fmt, lista, pesos, plural, tarjeta, texto, unidad)
from .models import Calculo
from .obra import ALTO_HABITUAL, ErrorMedidas, armar_elementos, calcular_superficies

UNO = Decimal(1)


@dataclass(frozen=True)
class Accion:
    clave: str
    funcion: Callable  # (usuario, parametros, respuesta) -> tarjeta
    descripcion: str = ''  # para el modelo de IA; vacía = solo desde un botón
    parametros: str = ''


def _bool(valor):
    return valor in (True, 1, '1', 'true', 'True', 'si', 'sí')


def _fecha(params, clave):
    try:
        return parse_date(texto(params, clave, 10))
    except ValueError:
        return None


# ---------------------------------------------------------------- hablar y orientarse

def responder(usuario, p, respuesta):
    return tarjeta(texto(p, 'texto', 2000) or respuesta or 'Contame qué necesitás: un presupuesto, una compra, calcular materiales…')


DESTINOS = {
    'inicio': ('Inicio', 'dashboard'), 'presupuesto_nuevo': ('Nuevo presupuesto', 'pos_presupuesto'), 'presupuestos': ('Presupuestos', 'presupuestos'),
    'ventas': ('Ventas', 'ventas'), 'clientes': ('Clientes', 'clientes'), 'inventario': ('Inventario', 'inventario'),
    'producto_nuevo': ('Nuevo producto', 'producto_crear'), 'compras': ('Compras', 'compras'), 'reposicion': ('Qué reponer', 'compras_reponer'),
    'ingreso_stock': ('Ingreso de mercadería', 'ingreso_stock'), 'proveedores': ('Proveedores', 'proveedores_list'), 'envios': ('Envíos', 'envios_pendientes'),
    'vehiculos': ('Vehículos', 'vehiculos_list'), 'choferes': ('Choferes', 'choferes_list'), 'informes': ('Informes', 'informes_gerencia'),
    'previsualizador': ('Previsualizador de obra', 'obra_previsualizador'), 'mezclas': ('Mezclas', 'obra_mezclas'),
    'solicitudes_obra': ('Solicitudes de obra', 'obra_solicitudes'),
}


def ir_a(usuario, p, respuesta):
    destino = DESTINOS.get(texto(p, 'destino'))
    if not destino:
        raise ErrorPedido('No conozco esa pantalla. Decime qué querés hacer y lo resolvemos.')
    if destino[1] not in pantallas(usuario):
        raise ErrorPedido(f'Tu rol no tiene acceso a {destino[0]}. Pedíselo a gerencia.')
    return tarjeta(respuesta or f'Eso está en {destino[0]}.', enlaces=[enlace(f'Ir a {destino[0]}', reverse(destino[1]))])


# ---------------------------------------------------------------- productos, stock y precios

def _celda_producto(p):
    return enlace(p.nombre, reverse('producto_editar', args=[p.pk]))


def buscar_productos(usuario, p, respuesta):
    nombres = [str(n.get('nombre') if isinstance(n, dict) else n or '') for n in lista(p, 'productos', 20)]
    nombres = [n for n in nombres if n.strip()]
    if not nombres:
        raise ErrorPedido('¿Qué producto buscás?')
    buscador, encontrados, faltan, dudas = Buscador(), [], [], False
    for nombre in nombres:
        r = buscador.buscar(nombre, maximo=6 if len(nombres) == 1 else 4)
        if not r.producto:
            faltan.append(nombre)
        elif r.seguro:
            encontrados.append(r.producto)
        else:
            dudas = True
            encontrados += r.opciones
    encontrados = list({x.pk: x for x in encontrados}.values())
    if not encontrados:
        raise ErrorPedido('No encontré ' + ', '.join(f'«{n}»' for n in faltan) + ' en el inventario.')
    if len(encontrados) == 1:
        x = encontrados[0]
        frase = f'{x.nombre}: {pesos(con_iva(x), 2)} con IVA. '
        frase += f'Hay {cuantos(x.stock_actual, x.unidad_medida)} en stock.' if x.stock_actual > 0 else 'No queda stock.'
    else:
        frase = 'Esto es lo más parecido que encontré:' if dudas else 'Acá va:'
    filas = [[_celda_producto(x), pesos(con_iva(x), 2), pesos(x.precio, 2),
              {'texto': cuantos(x.stock_actual, x.unidad_medida), 'alerta': x.stock_actual <= x.stock_critico}] for x in encontrados]
    return tarjeta(frase, tabla={'columnas': ['Producto', 'Con IVA', 'Sin IVA', 'Stock'], 'filas': filas},
                   avisos=['No encontré ' + ', '.join(f'«{n}»' for n in faltan) + '.'] if faltan else [],
                   botones=[boton('Hacer un presupuesto', 'armar_presupuesto', items=[{'producto_id': x.pk, 'cantidad': 1} for x in encontrados])]
                   if not dudas else [])


def _productos_por_filtro(p):
    """Productos de un pedido de cambio masivo. Exige al menos un filtro, o que digan «todos» de forma explícita."""
    qs, criterios = Producto.objects.all(), []
    if categoria := texto(p, 'categoria'):
        from productos.models import Categoria, Subcategoria
        candidatos = [(('categoria', c), c.nombre) for c in Categoria.objects.all()]
        candidatos += [(('subcategoria', s), s.nombre) for s in Subcategoria.objects.all()]
        encontrada = buscar_por_nombre(candidatos, categoria, minimo=0.7)
        if not encontrada:
            raise ErrorPedido(f'No encontré la categoría «{categoria}».')
        campo, objeto = encontrada[0]
        qs = qs.filter(**{campo: objeto})
        criterios.append(objeto.nombre)
    if nombre := texto(p, 'proveedor'):
        proveedor, _ = buscar_proveedor(nombre)
        if not proveedor:
            raise ErrorPedido(f'No encontré al proveedor «{nombre}».')
        qs = qs.filter(proveedores=proveedor)
        criterios.append(proveedor.nombre)
    productos = list(qs.distinct().order_by('nombre'))
    nombres = [n for n in lista(p, 'productos', 50) if n]
    if nombres:
        elegidos, buscador = {}, None
        for n in nombres:
            if isinstance(n, dict) and entero(n.get('producto_id')):
                elegidos.update({x.pk: x for x in productos if x.pk == entero(n['producto_id'])})
                continue
            buscadas = set(palabras(n.get('nombre') if isinstance(n, dict) else n))
            iguales = [x for x in productos if buscadas and buscadas <= set(palabras(x.nombre))]
            # «el cemento» son los cementos, no el porcelanato símil cemento.
            iguales = [x for x in iguales if palabras(x.nombre)[0] in buscadas] or iguales
            if not iguales:
                buscador = buscador or Buscador()
                r = buscador.buscar(n.get('nombre') if isinstance(n, dict) else n)
                iguales = [r.producto] if r.seguro and r.producto in productos else []
            if not iguales:
                raise ErrorPedido(f'No encontré «{n.get("nombre") if isinstance(n, dict) else n}» en el inventario.')
            elegidos.update({x.pk: x for x in iguales})
        productos = sorted(elegidos.values(), key=lambda x: x.nombre)
    elif not criterios and not _bool(p.get('todos')):
        raise ErrorPedido('¿A qué productos les cambio el precio? Decime cuáles, una categoría, un proveedor o «todos».')
    return productos


def cambiar_precios(usuario, p, respuesta):
    campo = 'costo' if texto(p, 'campo').lower() == 'costo' else 'precio'
    try:
        porcentaje = Decimal(str(p.get('porcentaje')).replace('%', '').replace(',', '.')) if p.get('porcentaje') not in (None, '') else None
    except ArithmeticError:
        porcentaje = None
    valor = decimal(p.get('valor'))
    if (porcentaje is None or not porcentaje.is_finite()) and not valor:
        raise ErrorPedido('¿Cuánto lo cambio? Por ejemplo: «subí 8 % los cementos» o «poné la cal a 7.500».')
    if porcentaje is not None and not (-90 <= porcentaje <= 1000 and porcentaje != 0):
        raise ErrorPedido('Ese porcentaje no parece correcto. Usá uno entre -90 % y 1000 %.')
    productos = _productos_por_filtro(p)
    if valor and len(productos) > 1:
        return tarjeta(f'Hay {len(productos)} productos que coinciden. ¿A cuál le pongo {pesos(valor, 2)}?', botones=[
            boton(x.nombre, 'cambiar_precios', campo=campo, valor=str(valor), con_iva=_bool(p.get('con_iva')), productos=[{'producto_id': x.pk}])
            for x in productos[:8]])
    cambios = []
    for x in productos:
        antes = getattr(x, campo)
        if valor:
            nuevo = valor / (1 + x.alicuota / 100) if _bool(p.get('con_iva')) and campo == 'precio' else valor
        else:
            nuevo = antes * (1 + porcentaje / 100)
        nuevo = Decimal(nuevo).quantize(Decimal('0.01'), ROUND_HALF_UP)
        if nuevo != antes and nuevo < Decimal('10000000000'):
            cambios.append({'id': x.pk, 'antes': str(antes), 'despues': str(nuevo)})
    if not cambios:
        raise ErrorPedido('Con eso no cambia ningún precio.')
    b = borradores.crear(usuario, 'precios', campo=campo, porcentaje=str(porcentaje) if not valor else None, cambios=cambios)
    que = 'el costo' if campo == 'costo' else 'el precio de venta'
    return tarjeta(f'Así quedaría {que}. No cambio nada hasta que lo confirmes.', borrador=b)


def deshacer_precios(usuario, p, respuesta):
    return borradores.deshacer_precios(usuario, p.get('borrador_id'))


# ---------------------------------------------------------------- superficies y materiales de obra

def calcular_superficie(usuario, p, respuesta):
    r = calcular_superficies(p.get('figuras'))
    medidas = [{'nombre': f['nombre'], 'detalle': f['cuenta'] + (f' · perímetro {fmt(f["perimetro"])} m' if f['perimetro'] else ''),
                'valor': f'{fmt(f["superficie"])} m²'} for f in r['filas']]
    if len(r['filas']) > 1:
        medidas.append({'nombre': 'Total', 'detalle': '', 'valor': f'{fmt(r["total"])} m²', 'total': True})
    if r['volumen']:
        medidas.append({'nombre': 'Volumen', 'detalle': 'superficie × espesor', 'valor': f'{fmt(r["volumen"], 3)} m³', 'total': True})
    frase = f'Son {fmt(r["total"])} m².' if not r['volumen'] else f'Son {fmt(r["total"])} m² y {fmt(r["volumen"], 3)} m³.'
    botones = []
    if r['total'] > 0:
        m2, nombre = round(r['total'], 2), r['filas'][0]['nombre'] if len(r['filas']) == 1 else ''
        base = {'superficie_m2': m2, **({'nombre': nombre} if nombre and not nombre.startswith('Superficie') else {})}
        botones = [boton('Materiales para el piso', 'calcular_obra', elementos=[{**base, 'tipo': 'PISO'}]),
                   boton('Pintura (2 manos)', 'calcular_obra', elementos=[{**base, 'tipo': 'PINTURA'}]),
                   boton('Pared de ladrillo', 'calcular_obra', elementos=[{**base, 'tipo': 'MURO'}])]
    return tarjeta(frase, medidas=medidas, botones=botones)


ROLES_BASICOS = ('CEMENTO', 'CAL', 'ARENA', 'PIEDRA')


def _utilizable(p):
    """¿Tiene cargado lo necesario para pasar m² o kg a unidades de venta?"""
    rol, u = p['rol_construccion'], p['unidad_medida']
    if rol == 'LADRILLO':
        return bool(p['largo_cm'] and p['ancho_cm'] and p['alto_cm'])
    if rol in ROLES_BASICOS:
        return bool(p['contenido_por_unidad']) or (rol in ('CEMENTO', 'CAL') and u == 'KG') or (rol in ('ARENA', 'PIEDRA') and u == 'M3')
    if rol == 'HIERRO':
        return bool(p['peso_kg'] or p['contenido_por_unidad']) or u == 'KG'
    return bool(p['rendimiento_m2']) or (rol == 'CERAMICO' and u == 'M2')


# Lo que figura con ese uso pero no sirve para cualquier trabajo: solo se usa si lo piden por su nombre.
NO_POR_DEFECTO = {'CEMENTO': {'albanileria'}, 'CERAMICO': {'pared', 'revestimiento'}, 'PINTURA': {'impermeabilizante', 'techo', 'membrana', 'esmalte'}}


def _materiales_por_defecto(productos, elegidos):
    """rol -> el producto que más vende el corralón, de los que tienen datos técnicos y stock. Respeta los ya elegidos."""
    desde = timezone.now() - timedelta(days=180)
    vendido = dict(DetalleVenta.objects.filter(venta__anulada_el__isnull=True, venta__fecha__gte=desde, producto_id__in=productos).values_list('producto')
                   .annotate(n=Count('venta', distinct=True)).order_by())

    def mejor(rol, prefiere=lambda nombre: True):
        candidatos = [(pid, p, set(palabras(p['nombre']))) for pid, p in productos.items() if p['rol_construccion'] == rol]
        candidatos.sort(key=lambda c: (_utilizable(c[1]), not c[2] & NO_POR_DEFECTO.get(rol, set()), prefiere(c[2]),
                                       c[1]['stock_actual'] > 0, vendido.get(c[0], 0), c[1]['stock_actual']), reverse=True)
        return candidatos[0][0] if candidatos else None

    for rol in NOMBRE_ROL:
        if rol not in elegidos and rol != 'ADHESIVO' and mejor(rol):
            elegidos[rol] = mejor(rol)
    if 'ADHESIVO' not in elegidos and mejor('ADHESIVO'):  # el porcelanato lleva su propio pegamento
        porcelanato = 'CERAMICO' in elegidos and 'porcelanato' in palabras(productos[elegidos['CERAMICO']]['nombre'])
        elegidos['ADHESIVO'] = mejor('ADHESIVO', lambda nombre: ('porcelanato' in nombre) == porcelanato)
    return elegidos


def _elegir_materiales(pedidos, productos):
    """Combina lo que pidió la persona («con hueco del 18») con los productos por defecto."""
    elegidos, sin_encontrar, buscador = {}, [], None
    for rol, nombre in (pedidos.items() if isinstance(pedidos, dict) else ()):
        rol = str(rol).strip().upper()
        if rol not in NOMBRE_ROL or not nombre:
            continue
        if entero(nombre) in productos and productos[entero(nombre)]['rol_construccion'] == rol:
            elegidos[rol] = entero(nombre)
            continue
        buscador = buscador or Buscador()
        del_rol = [x for x in buscador.buscar(str(nombre), maximo=40).opciones if x.rol_construccion == rol]
        if del_rol:
            elegidos[rol] = del_rol[0].pk
        else:
            sin_encontrar.append((rol, nombre))
    pedidos_ok = set(elegidos)
    _materiales_por_defecto(productos, elegidos)
    avisos = [f'No encontré «{nombre}» entre los productos de obra' + (f': usé {productos[elegidos[rol]]["nombre"]}.' if rol in elegidos else '.')
              for rol, nombre in sin_encontrar]
    return elegidos, pedidos_ok, avisos


def _items_calculo(resultado):
    return [(m['producto_id'], m['unidades']) for m in resultado['materiales'] if m['unidades']]


def calcular_obra(usuario, p, respuesta):
    productos, mezclas = _productos_obra(), _mezclas()
    if not productos:
        raise ErrorPedido('Todavía no hay productos con «Uso en obra» cargado. En Inventario, editá los ladrillos, el cemento, la arena, etc. y elegiles el uso.')
    elegidos, pedidos, avisos = _elegir_materiales(p.get('materiales'), productos)
    elementos, avisos_medidas = armar_elementos(p.get('ambientes'), p.get('elementos'), elegidos)
    proyecto = {'basicos': {r: elegidos[r] for r in ROLES_BASICOS if r in elegidos}, 'elementos': elementos}
    r = calcular_proyecto(proyecto, productos, mezclas)
    avisos += avisos_medidas + r['advertencias']
    for e in r['elementos']:
        avisos += [f'{e["nombre"]}: {a}' for a in e['advertencias']]
    con_alto = [e for e in [*lista(p, 'ambientes'), *lista(p, 'elementos')] if isinstance(e, dict)
                and str(e.get('tipo') or 'AMBIENTE').upper() in ('AMBIENTE', 'MURO', 'REVOQUE', 'PINTURA')
                and not e.get('alto') and not e.get('superficie_m2')]
    if con_alto and any('alto' in e for e in elementos):
        avisos.append(f'No me dijiste el alto: usé {fmt(ALTO_HABITUAL)} m.')
    Calculo.objects.update_or_create(usuario=usuario, defaults={'proyecto': proyecto})

    medidas = [{'nombre': e['nombre'], 'detalle': _detalle_elemento(e, elementos[i]), 'valor': _valor_elemento(e)} for i, e in enumerate(r['elementos'])]
    filas = [[m['nombre'], {'texto': cuantos(m['unidades'], m['unidad_venta']) if m['unidades'] is not None else '—', 'alerta': not m['stock_suficiente']},
              pesos(m['subtotal_con_iva'])] for m in r['materiales']]
    if any(m['rol'] not in pedidos for m in r['materiales']):
        avisos.append('Donde no me dijiste el producto usé el que más vendés. Para cambiarlo, decime por ejemplo «hacelo con hueco del 18».')
    faltan = [m['nombre'] for m in r['materiales'] if m['unidades'] and not m['stock_suficiente']]
    if faltan:
        avisos.append('No alcanza el stock de ' + ', '.join(faltan) + '.')
    hay_items = bool(_items_calculo(r))
    return tarjeta(
        f'Materiales para {plural(len(elementos), "parte")} de obra: {pesos(r["totales"]["total"])} con IVA. '
        'Son cantidades estimadas, con desperdicio incluido.' if hay_items else 'Calculé las medidas, pero faltan datos para saber cuántos materiales van.',
        medidas=medidas, avisos=list(dict.fromkeys(avisos)),
        tabla={'columnas': ['Material', 'Cantidad', 'Con IVA'], 'filas': filas} if filas else None,
        botones=[boton('Armar presupuesto', 'armar_presupuesto', usar_calculo=True)] if hay_items else [],
        enlaces=[enlace('Ver en el previsualizador', reverse('obra_previsualizador'), guardar={'clave': 'nexo_obra_import', 'datos': proyecto})])


def _detalle_elemento(e, original):
    m, partes = e['metricas'], []
    if original['tipo'] in ('MURO', 'REVOQUE', 'PINTURA'):
        partes.append(f'{fmt(original["largo"])} × {fmt(original["alto"])}')
        if original.get('aberturas'):
            partes.append(plural(len(original['aberturas']), 'abertura descontada', 'aberturas descontadas'))
    elif original['tipo'] in ('CONTRAPISO', 'HORMIGON'):
        partes.append(f'{fmt(m.get("espesor_cm", 0))} cm de espesor · {fmt(m.get("volumen_m3", 0))} m³')
    return ' · '.join(partes)


def _valor_elemento(e):
    return f'{fmt(e["metricas"]["superficie_m2"])} m²'


# ---------------------------------------------------------------- armar renglones

def _filas_pedidas(items, con_costo=False):
    """Renglones a partir de [{producto_id?, nombre, cantidad, unidad, costo}]."""
    buscador, filas = None, []
    por_id = Producto.objects.in_bulk([i for i in (entero(x.get('producto_id')) for x in items if isinstance(x, dict)) if i])
    for item in items:
        if not isinstance(item, dict):
            item = {'nombre': str(item)}
        nombre, pedida = texto(item, 'nombre', 255), texto(item, 'unidad', 10).upper()
        cantidad = decimal(item.get('cantidad'), UNO)
        p = por_id.get(entero(item.get('producto_id')))
        if p:
            r = Resultado(nombre if normalizar(nombre) != normalizar(p.nombre) else '', p, 1.0, True, [p])
        elif nombre or item.get('codigo'):
            buscador = buscador or Buscador()
            r = buscador.buscar(nombre, texto(item, 'codigo', 50))
        else:
            continue
        nota, revisar = '', not r.seguro
        costo = decimal(item.get('costo')) if con_costo else None
        if r.producto:
            convertida, nota, dudosa = convertir_cantidad(r.producto, cantidad, pedida)
            if costo and convertida and convertida != cantidad:  # 500 kg a $X el kilo -> tantas barras a $Y
                costo = (costo * cantidad / convertida).quantize(Decimal('0.01'), ROUND_HALF_UP)
            cantidad, revisar = convertida, revisar or dudosa
        filas.append(fila(r, cantidad, item.get('codigo'), costo, nota, revisar, pedida))
    return filas


def _aviso_revisar(filas):
    sin_producto = sum(1 for f in filas if not f['producto_id'])
    dudosas = sum(1 for f in filas if f['revisar'] and f['producto_id'])
    avisos = []
    if sin_producto:
        avisos.append(f'No encontré {plural(sin_producto, "producto")} en el inventario: elegilo o sacalo de la lista.' if sin_producto == 1
                      else f'No encontré {sin_producto} productos en el inventario: elegilos o sacalos de la lista.')
    if dudosas:
        avisos.append(f'Revisá {plural(dudosas, "renglón marcado", "renglones marcados")}: no estoy seguro de que sea ese producto.')
    return avisos


def _campo_cliente(nombre, anterior=None):
    """(clientes para elegir, elegido, nombre para crear, aviso)."""
    if not nombre:
        if anterior:
            return anterior['clientes'], anterior['campos'].get('cliente'), anterior.get('cliente_nuevo'), ''
        return [], FINAL, '', ''
    if normalizar(nombre) == 'consumidor final':
        return [], FINAL, '', ''
    encontrados = buscar_clientes(nombre)
    ids = [c.pk for c in encontrados]
    exactos = [c.pk for c in encontrados if normalizar(str(c)) == normalizar(nombre)]
    if len(ids) == 1 or len(exactos) == 1:
        return ids, exactos[0] if exactos else ids[0], nombre, ''
    if ids:
        return ids, None, nombre, f'Hay {len(ids)} clientes parecidos a «{nombre}»: elegí cuál es.'
    return [], NUEVO, nombre, f'«{nombre}» no está en Clientes: lo creo al confirmar.'


# ---------------------------------------------------------------- presupuestos

def _sigue_igual(antes, ahora):
    """True si quedan al menos la mitad de los productos que tenía el borrador."""
    antes, ahora = ({f['producto_id'] for f in filas if f['producto_id']} for filas in (antes, ahora))
    return len(antes & ahora) * 2 >= len(antes)


def armar_presupuesto(usuario, p, respuesta):
    abierto = borradores.abierto(usuario)
    abierto = abierto if abierto and abierto.tipo == 'presupuesto' and not _bool(p.get('nuevo')) else None
    anterior, avisos, proyecto = (abierto.datos if abierto else None), [], None
    pid = entero(p.get('presupuesto_id')) or (anterior or {}).get('presupuesto_id')
    items, filas = lista(p, 'items'), []

    if _bool(p.get('usar_calculo')):
        calculo = Calculo.objects.filter(usuario=usuario).first()
        if not calculo:
            raise ErrorPedido('Todavía no calculamos ninguna obra. Pasame las medidas y qué querés hacer.')
        proyecto = calculo.proyecto
        r = calcular_proyecto(proyecto, _productos_obra(), _mezclas())
        productos = Producto.objects.in_bulk([i for i, _ in _items_calculo(r)])
        filas = [fila_producto(productos[i], decimal(n)) for i, n in _items_calculo(r)]
        if not filas:
            raise ErrorPedido('Al último cálculo le faltan datos de los productos para saber cuántas unidades van.')
    elif anterior and anterior.get('presupuesto_id') == pid:
        proyecto = anterior.get('proyecto')

    presupuesto = None
    if pid:
        presupuesto = Presupuesto.objects.select_related('cliente').filter(pk=pid).first()
        if not presupuesto:
            raise ErrorPedido(f'No encontré el presupuesto #{pid}.')
        if hasattr(presupuesto, 'venta_asociada'):
            raise ErrorPedido(f'El presupuesto #{pid} ya se convirtió en venta: no se puede cambiar. Puedo armarte uno nuevo.')

    pedidas = _filas_pedidas(items)
    if presupuesto and not (anterior and anterior.get('presupuesto_id') == pid) and not filas:
        # Cambiar uno guardado: lo que ya tenía + lo que se pidió (misma línea = nueva cantidad; 0 = sacar).
        nuevas = {f['producto_id']: f for f in pedidas if f['producto_id']}
        for d in presupuesto.detalles.select_related('producto'):
            cambio = nuevas.pop(d.producto_id, None)
            if cambio is None or Decimal(cambio['cantidad']) > 0:
                filas.append(cambio or fila_producto(d.producto, d.cantidad))
        filas += [f for f in pedidas if not f['producto_id'] or f['producto_id'] in nuevas]
    else:
        filas += pedidas
    filas = [f for f in filas if Decimal(f['cantidad']) > 0]
    if items and anterior and proyecto and not _bool(p.get('usar_calculo')) and not _sigue_igual(anterior['filas'], filas):
        proyecto = None  # cambió casi todo: ya no es el presupuesto de esa obra
    if not filas and anterior and not items:  # solo cambió el cliente o la fecha
        filas = anterior['filas']
    if not filas:
        raise ErrorPedido('¿Qué materiales le ponemos al presupuesto? Decime producto y cantidad, o mandame una foto de la lista.')

    nombre = texto(p, 'cliente', 100)
    clientes, elegido, nuevo, aviso = _campo_cliente(nombre, anterior)
    if presupuesto and not nombre and not anterior:
        clientes, elegido, nuevo = [presupuesto.cliente_id], presupuesto.cliente_id, ''
    entrega = _fecha(p, 'fecha_entrega') or (presupuesto.fecha_entrega if presupuesto and not anterior else None)
    campos = {'cliente': elegido, 'fecha_entrega': entrega.isoformat() if entrega else (anterior or {}).get('campos', {}).get('fecha_entrega', ''),
              'informe': (anterior or {}).get('campos', {}).get('informe', True)}
    b = borradores.crear(usuario, 'presupuesto', campos=campos, clientes=clientes, cliente_nuevo=nuevo, presupuesto_id=pid, proyecto=proyecto, filas=filas)
    avisos += [aviso] if aviso else []
    avisos += _aviso_revisar(filas)
    return tarjeta('Te lo dejo armado. Revisá cantidades y cliente, y confirmalo.' if not avisos else 'Te lo dejo armado. Antes de confirmar, mirá esto:',
                   avisos=avisos, borrador=b)


def ver_presupuestos(usuario, p, respuesta):
    qs, numero, nombre = Presupuesto.objects.select_related('cliente', 'venta_asociada').order_by('-id'), entero(p.get('numero')), texto(p, 'cliente')
    if numero:
        qs = qs.filter(pk=numero)
    if nombre:
        clientes = buscar_clientes(nombre)
        if not clientes:
            raise ErrorPedido(f'No encontré al cliente «{nombre}».')
        qs = qs.filter(cliente__in=clientes)
    estado = texto(p, 'estado').lower()
    if estado == 'abiertos':
        qs = qs.filter(venta_asociada__isnull=True)
    elif estado == 'vendidos':
        qs = qs.filter(venta_asociada__isnull=False)
    total, encontrados = qs.count(), list(qs[:10])
    if not encontrados:
        raise ErrorPedido('No hay presupuestos con esas condiciones.')
    filas = [[enlace(f'#{x.pk}', reverse('presupuesto_detalle', args=[x.pk])), str(x.cliente), f'{timezone.localtime(x.fecha_creacion):%d/%m}',
              pesos(x.total), 'Vendido' if hasattr(x, 'venta_asociada') else 'Abierto'] for x in encontrados]
    botones = [boton('Cambiarlo', 'armar_presupuesto', presupuesto_id=numero)] if numero and not hasattr(encontrados[0], 'venta_asociada') else []
    return tarjeta(f'{plural(total, "presupuesto")}{", te muestro los últimos 10" if total > 10 else ""}:', botones=botones,
                   tabla={'columnas': ['N.º', 'Cliente', 'Fecha', 'Total', 'Estado'], 'filas': filas}, enlaces=[enlace('Ver todos', reverse('presupuestos'))])


# ---------------------------------------------------------------- compras

def _campos_proveedor(nombre, cuit='', anterior=None):
    """(elegido, nombre para crear, aviso)."""
    proveedor, _ = buscar_proveedor(nombre, cuit)
    if proveedor:
        return proveedor.pk, '', ''
    if nombre:
        return NUEVO, nombre, f'«{nombre}» no está en Proveedores: lo creo al confirmar.'
    if anterior:
        return anterior['campos'].get('proveedor'), anterior.get('proveedor_nuevo', ''), ''
    return None, '', 'No sé a qué proveedor es: elegilo antes de confirmar.'


def reponer(usuario, p, respuesta):
    nombre, proveedor = texto(p, 'proveedor'), None
    if nombre:
        proveedor, _ = buscar_proveedor(nombre)
        if not proveedor:
            raise ErrorPedido(f'No encontré al proveedor «{nombre}».')
    grupos = compras.sugerir_reposicion(proveedor)
    if not grupos:
        return tarjeta('No hay nada urgente para reponer: ningún producto está en stock crítico, o ya viene en camino.')
    filas, botones = [], []
    for g in grupos:
        quien = g['proveedor'].nombre if g['proveedor'] else 'Sin proveedor'
        filas += [[_celda_producto(i['producto']), quien, cuantos(i['producto'].stock_actual, i['producto'].unidad_medida),
                   cuantos(i['cantidad'], i['producto'].unidad_medida)] for i in g['items']]
        if g['proveedor']:
            botones.append(boton(f'Armar pedido a {quien}', 'pedir_a_proveedor', proveedor_id=g['proveedor'].pk, reponer=True))
    total = sum(g['total'] for g in grupos)
    return tarjeta(f'Conviene reponer {plural(len(filas), "producto")}: unos {pesos(total)} + IVA. Lo calculé con lo que se vendió en los últimos 30 días.',
                   tabla={'columnas': ['Producto', 'Proveedor', 'Quedan', 'Pedir'], 'filas': filas[:40]}, botones=botones[:6],
                   enlaces=[enlace('Ver reposición', reverse('compras_reponer'))])


def pedir_a_proveedor(usuario, p, respuesta):
    abierto = borradores.abierto(usuario)
    anterior = abierto.datos if abierto and abierto.tipo == 'compra' and not _bool(p.get('nuevo')) else None
    nombre = texto(p, 'proveedor')
    if entero(p.get('proveedor_id')):
        proveedor = Proveedor.objects.filter(pk=entero(p['proveedor_id'])).first()
        nombre = proveedor.nombre if proveedor else ''
    elegido, nuevo, aviso = _campos_proveedor(nombre, anterior=anterior)
    if _bool(p.get('reponer')):
        proveedor = Proveedor.objects.filter(pk=elegido).first() if elegido not in (None, NUEVO) else None
        if not proveedor:
            raise ErrorPedido('¿A qué proveedor le hacemos el pedido?')
        filas = [fila_producto(i['producto'], i['cantidad'], i['costo']) for g in compras.sugerir_reposicion(proveedor) for i in g['items']]
        if not filas:
            raise ErrorPedido(f'No hay nada urgente para pedirle a {proveedor.nombre}. Si querés pedir igual, decime qué y cuánto.')
        filas += _filas_pedidas(lista(p, 'items'), con_costo=True)
    else:
        filas = _filas_pedidas(lista(p, 'items'), con_costo=True) or (anterior['filas'] if anterior else [])
    filas = [f for f in filas if Decimal(f['cantidad']) > 0]
    if not filas:
        raise ErrorPedido('¿Qué hay que comprar? Decime producto y cantidad, o pedime «qué hay que reponer».')
    costos = dict(Producto.objects.filter(pk__in=[f['producto_id'] for f in filas if isinstance(f['producto_id'], int)]).values_list('pk', 'costo'))
    for f in filas:
        if not f['costo'] and f['producto_id'] in costos:
            f['costo'] = str(costos[f['producto_id']])
    esperada = _fecha(p, 'fecha_esperada')
    campos = {'proveedor': elegido, 'fecha_esperada': esperada.isoformat() if esperada else (anterior or {}).get('campos', {}).get('fecha_esperada', '')}
    b = borradores.crear(usuario, 'compra', campos=campos, proveedor_nuevo=nuevo, filas=filas)
    return tarjeta('Así queda el pedido. Los costos son los últimos que tenés cargados. El stock no cambia hasta que llegue la mercadería.',
                   avisos=([aviso] if aviso else []) + _aviso_revisar(filas), borrador=b)


def cargar_factura(usuario, p, respuesta):
    abierto = borradores.abierto(usuario)
    anterior = abierto.datos if abierto and abierto.tipo == 'ingreso' else None
    filas = [f for f in _filas_pedidas(lista(p, 'items'), con_costo=True) if Decimal(f['cantidad']) > 0]
    if not filas:
        if not (anterior and not lista(p, 'items')):
            raise ErrorPedido('No pude leer los renglones. Probá con una foto más derecha y con buena luz, o el PDF.')
        filas = anterior['filas']
    elif _bool(p.get('iva_incluido')):
        alicuotas = dict(Producto.objects.filter(pk__in=[f['producto_id'] for f in filas if f['producto_id']]).values_list('pk', 'alicuota'))
        for f in filas:
            if f['costo']:
                f['costo'] = str((Decimal(f['costo']) / (1 + alicuotas.get(f['producto_id'], Decimal(21)) / 100)).quantize(Decimal('0.01'), ROUND_HALF_UP))
    for f in filas:  # lo que no está en el inventario se puede crear
        if not f['producto_id'] and f['leido']:
            f['producto_id'], f['revisar'] = NUEVO, True

    nombre, cuit = texto(p, 'proveedor'), texto(p, 'cuit', 20)
    elegido, nuevo, aviso = _campos_proveedor(nombre, cuit, anterior)
    comprobante = texto(p, 'comprobante', 60) or (anterior or {}).get('campos', {}).get('comprobante', '')
    avisos, pedidos = [aviso] if aviso else [], []
    if isinstance(elegido, int):
        repetida = compras.compra_repetida(Proveedor(pk=elegido), comprobante)
        if repetida and repetida.recibida_el:
            avisos.append(f'Ojo: el comprobante {comprobante} ya está cargado en la compra #{repetida.pk}.')
        # ¿Es la mercadería de un pedido que estaba esperando? El que más productos comparte.
        ids = {f['producto_id'] for f in filas}
        puntuados = [(len(ids & set(c.detalles.values_list('producto_id', flat=True))), c.pk)
                     for c in Compra.objects.filter(proveedor_id=elegido, estado__in=Compra.PENDIENTES)[:20]]
        pedidos = [pk for n, pk in sorted(puntuados, reverse=True) if n]
    nuevos = sum(1 for f in filas if f['producto_id'] == NUEVO)
    if nuevos:
        avisos.append(f'{plural(nuevos, "producto no está", "productos no están")} en el inventario: se {"crea" if nuevos == 1 else "crean"} al confirmar, '
                      'salvo que elijas otro de la lista.')
    if sum(1 for f in filas if f['revisar']) > nuevos:
        avisos += _aviso_revisar([f for f in filas if f['producto_id'] != NUEVO])
    if any(not f['costo'] or Decimal(f['costo']) == 0 for f in filas):
        avisos.append('Hay renglones sin costo (los remitos no siempre lo traen): se mantiene el que ya tenía el producto.')
    fecha = _fecha(p, 'fecha')
    b = borradores.crear(usuario, 'ingreso', proveedor_nuevo=nuevo, cuit=cuit, pedidos=pedidos, filas=filas,
                         fecha=fecha.isoformat() if fecha and fecha <= timezone.localdate() else None,
                         campos={'proveedor': elegido, 'comprobante': comprobante, 'pedido': pedidos[0] if pedidos else '',
                                 'mantener_margen': _bool(p.get('mantener_margen')) or bool((anterior or {}).get('campos', {}).get('mantener_margen'))})
    return tarjeta(f'Leí {plural(len(filas), "renglón", "renglones")}. Compará con el papel y confirmá para sumarlo al stock.', avisos=avisos, borrador=b)


def _pendientes(p):
    qs = Compra.objects.filter(estado__in=Compra.PENDIENTES).select_related('proveedor')
    if entero(p.get('compra_id')):
        qs = Compra.objects.filter(pk=entero(p['compra_id'])).select_related('proveedor')
    elif nombre := texto(p, 'proveedor'):
        proveedor, _ = buscar_proveedor(nombre)
        if not proveedor:
            raise ErrorPedido(f'No encontré al proveedor «{nombre}».')
        qs = qs.filter(proveedor=proveedor)
    return list(qs[:12])


def recibir_pedido(usuario, p, respuesta):
    pedidos = _pendientes(p)
    if not pedidos:
        raise ErrorPedido('No hay pedidos pendientes de recibir. Si llegó mercadería sin pedido, mandame la foto de la factura o el remito.')
    if len(pedidos) > 1:
        return tarjeta('¿Cuál llegó?', botones=[
            boton(f'#{c.pk} · {c.nombre_proveedor} · {c.fecha:%d/%m}', 'recibir_pedido', compra_id=c.pk, items=lista(p, 'items')) for c in pedidos])
    compra = pedidos[0]
    if not compra.pendiente:
        raise ErrorPedido(f'El pedido #{compra.pk} ya está {compra.get_estado_display().lower()}.')
    detalles = [d for d in compra.detalles.select_related('producto') if d.falta > 0]
    filas = {d.producto_id: fila_producto(d.producto, d.falta, d.costo_unitario, f'pediste {cuantos(d.falta, d.producto.unidad_medida)}') for d in detalles}
    avisos = []
    for f in _filas_pedidas(lista(p, 'items')):  # solo lo que llegó distinto
        if f['producto_id'] in filas:
            filas[f['producto_id']]['cantidad'] = f['cantidad']
        elif f['producto_id']:
            avisos.append(f'«{f["leido"]}» no estaba en el pedido: si llegó, cargalo con la foto del remito.')
    filas = [f for f in filas.values() if Decimal(f['cantidad']) > 0]
    b = borradores.crear(usuario, 'recepcion', compra_id=compra.pk, proveedor=compra.nombre_proveedor, version=compra.version, filas=filas,
                         campos={'comprobante': '' if compra.recibida_el else compra.comprobante, 'mantener_margen': False})
    return tarjeta('Corregí lo que haya llegado distinto. Lo que falte sigue pendiente.', avisos=avisos, borrador=b)


def ver_compras(usuario, p, respuesta):
    qs = Compra.objects.select_related('proveedor').annotate(neto=Sum(F('detalles__cantidad') * F('detalles__costo_unitario')))
    if texto(p, 'estado').lower() != 'todas':
        qs = qs.filter(estado__in=Compra.PENDIENTES)
    if nombre := texto(p, 'proveedor'):
        proveedor, _ = buscar_proveedor(nombre)
        if not proveedor:
            raise ErrorPedido(f'No encontré al proveedor «{nombre}».')
        qs = qs.filter(proveedor=proveedor)
    encontradas = list(qs[:12])
    if not encontradas:
        return tarjeta('No hay compras pendientes de recibir.' if texto(p, 'estado').lower() != 'todas' else 'Todavía no hay compras registradas.',
                       enlaces=[enlace('Ir a Compras', reverse('compras'))])
    filas = [[enlace(f'#{c.pk}', reverse('compra_detalle', args=[c.pk])), c.nombre_proveedor, f'{c.fecha:%d/%m}', c.get_estado_display(), pesos(c.neto or 0)]
             for c in encontradas]
    return tarjeta('Estas son las compras:', tabla={'columnas': ['N.º', 'Proveedor', 'Fecha', 'Estado', 'Neto'], 'filas': filas},
                   enlaces=[enlace('Ver todas', reverse('compras'))])


# ---------------------------------------------------------------- clientes

def crear_cliente(usuario, p, respuesta):
    campos = {k: texto(p, k, 300) for k in ('nombre', 'apellido', 'telefono', 'mail', 'direcciones')}
    campos['cuit'] = ''.join(c for c in texto(p, 'cuit', 20) if c.isdigit())
    condicion = texto(p, 'condicion_fiscal').upper()
    campos['condicion_fiscal'] = condicion if condicion in ('RI', 'MT', 'EX', 'CF') else 'CF'
    if not campos['nombre']:
        raise ErrorPedido('¿Cómo se llama el cliente?')
    avisos = []
    parecidos = [c for c in buscar_clientes(campos['cuit'] or f'{campos["nombre"]} {campos["apellido"]}')
                 if (campos['cuit'] and c.cuit == campos['cuit']) or normalizar(str(c)) == normalizar(f'{campos["nombre"]} {campos["apellido"]}')]
    if parecidos:
        avisos.append(f'Ya hay un cliente así: {parecidos[0]}. Fijate que no sea el mismo.')
    if not campos['cuit']:
        avisos.append('Falta el CUIT o DNI: es obligatorio.')
    return tarjeta('Completá lo que falte y lo creo.', avisos=avisos, borrador=borradores.crear(usuario, 'cliente', campos=campos))


def ver_cliente(usuario, p, respuesta):
    encontrados = buscar_clientes(texto(p, 'cliente'))
    if not encontrados:
        raise ErrorPedido(f'No encontré al cliente «{texto(p, "cliente")}».')
    if len(encontrados) > 1:
        return tarjeta('Encontré varios:', tabla={'columnas': ['Cliente', 'CUIT o DNI', 'Teléfono'], 'filas': [
            [enlace(str(c), reverse('cliente_detalle', args=[c.pk])), c.cuit or '—', c.telefono or '—'] for c in encontrados]})
    c = encontrados[0]
    ventas = Venta.vigentes.filter(cliente=c).aggregate(
        n=Count('id'), total=Sum('totales'), ultima=Max('fecha'), deuda=Sum('totales', filter=Q(estado_pago='IMPAGA')))
    medidas = [{'nombre': 'Compras', 'detalle': f'última el {timezone.localtime(ventas["ultima"]):%d/%m/%Y}' if ventas['ultima'] else 'todavía no compró',
                'valor': f'{ventas["n"]} · {pesos(ventas["total"] or 0)}'}]
    if ventas['deuda']:
        medidas.append({'nombre': 'Debe', 'detalle': 'ventas impagas', 'valor': pesos(ventas['deuda']), 'total': True})
    contacto = ' · '.join(x for x in [c.telefono, c.mail, c.direcciones] if x)
    return tarjeta(f'{c}. {contacto}' if contacto else str(c), medidas=medidas,
                   enlaces=[enlace('Ver ficha', reverse('cliente_detalle', args=[c.pk]))])


def ver_deudas(usuario, p, respuesta):
    filas = (Venta.vigentes.filter(estado_pago='IMPAGA').values('cliente_id', 'cliente__nombre', 'cliente__apellido')
             .annotate(total=Sum('totales'), n=Count('id'), vieja=Max('fecha')).order_by('-total'))
    if not filas:
        return tarjeta('No hay ventas impagas.')
    total = sum(f['total'] for f in filas)
    return tarjeta(f'{plural(len(filas), "cliente debe", "clientes deben")} {pesos(total)} en total.', tabla={
        'columnas': ['Cliente', 'Ventas', 'Debe'],
        'filas': [[enlace(' '.join(x for x in (f['cliente__nombre'], f['cliente__apellido']) if x), reverse('cliente_detalle', args=[f['cliente_id']]))
                   if f['cliente_id'] else 'Mostrador', str(f['n']), pesos(f['total'])] for f in filas[:15]]})


# ---------------------------------------------------------------- ventas y envíos

PERIODOS = {'hoy': 'hoy', 'ayer': 'ayer', '7d': 'los últimos 7 días', '30d': 'los últimos 30 días', 'mes': 'este mes', 'mes_anterior': 'el mes pasado',
            'anio': 'este año'}


def _rango(p):
    hoy, periodo = timezone.localdate(), texto(p, 'periodo').lower() or 'hoy'
    desde, hasta = _fecha(p, 'desde'), _fecha(p, 'hasta')
    if desde:
        hasta = max(desde, hasta or desde)
        return desde, hasta, f'el {desde:%d/%m}' if desde == hasta else f'entre el {desde:%d/%m} y el {hasta:%d/%m}'
    primero = hoy.replace(day=1)
    rangos = {'hoy': (hoy, hoy), 'ayer': (hoy - timedelta(days=1),) * 2, '7d': (hoy - timedelta(days=6), hoy), '30d': (hoy - timedelta(days=29), hoy),
              'mes': (primero, hoy), 'mes_anterior': ((primero - timedelta(days=1)).replace(day=1), primero - timedelta(days=1)),
              'anio': (hoy.replace(month=1, day=1), hoy)}
    periodo = periodo if periodo in rangos else 'hoy'
    return *rangos[periodo], PERIODOS[periodo]


def resumen_ventas(usuario, p, respuesta):
    from informes.views import _kpis_ventas, _pct, _tabla_productos, _ventas, periodo_anterior
    desde, hasta, nombre = _rango(p)
    k, antes = _kpis_ventas(_ventas(desde, hasta)), _kpis_ventas(_ventas(*periodo_anterior(desde, hasta)))
    enlaces = [enlace('Ver informe', f'{reverse("informes_gerencia")}?p=custom&desde={desde}&hasta={hasta}')]
    if not k['n']:
        return tarjeta(f'No hay ventas registradas {nombre}.', enlaces=enlaces)
    cambio = _pct(k['total'], antes['total'])
    comparado = f'{fmt(abs(cambio), 0)} % {"más" if cambio >= 0 else "menos"} que en el período anterior' if cambio is not None else ''
    medidas = [{'nombre': 'Vendido', 'detalle': comparado, 'valor': pesos(k['total']), 'total': True},
               {'nombre': 'Ventas', 'detalle': f'promedio {pesos(k["ticket"])}', 'valor': str(k['n'])},
               {'nombre': 'Ganancia', 'detalle': k['margen_txt'], 'valor': pesos(k['ganancia'])}]
    top = _tabla_productos(desde, hasta, 5)
    return tarjeta(f'Ventas de {nombre}: {pesos(k["total"])}.' if not nombre.startswith(('el ', 'entre')) else f'Se vendió {pesos(k["total"])} {nombre}.',
                   medidas=medidas, enlaces=enlaces,
                   tabla={'columnas': ['Lo más vendido', 'Cantidad', 'Neto'], 'filas': [[t['nombre'], cuantos(t['cantidad'], t['unidad']), pesos(t['facturado'])] for t in top]})


def ver_envios(usuario, p, respuesta):
    hoy = timezone.localdate()
    qs = Envio.objects.exclude(estado__in=['E', 'X']).select_related('venta__cliente', 'chofer').order_by('fecha_programada', 'id')
    fecha = _fecha(p, 'fecha')
    if fecha:
        qs = qs.filter(fecha_programada=fecha)
    envios, total = list(qs[:15]), qs.count()
    enlaces = [enlace('Ver envíos', reverse('envios_pendientes'))]
    if not envios:
        return tarjeta(f'No hay envíos pendientes{f" para el {fecha:%d/%m}" if fecha else ""}.', enlaces=enlaces)
    atrasados = qs.filter(fecha_programada__lt=hoy).count()
    filas = [[{'texto': f'{e.fecha_programada:%d/%m}', 'alerta': e.fecha_programada < hoy}, enlace(str(e.venta.cliente or 'Mostrador'), reverse('venta_detalle', args=[e.venta_id])),
              e.direccion_entrega, e.get_estado_display()] for e in envios]
    return tarjeta(f'Hay {plural(total, "envío pendiente", "envíos pendientes")}{f", {atrasados} con fecha vencida" if atrasados else ""}.',
                   tabla={'columnas': ['Fecha', 'Cliente', 'Dirección', 'Estado'], 'filas': filas}, enlaces=enlaces)


# ---------------------------------------------------------------- catálogo

_ITEMS = '[{"nombre","cantidad","unidad"|null,"producto_id" si ya lo conocés}]'
_ABERTURAS = '[{"tipo":PUERTA|VENTANA|PORTON|VANO,"cantidad","ancho","alto"}] (ancho y alto solo si los dijo)'

ACCIONES = {a.clave: a for a in (
    Accion('responder', responder, 'Contestar una pregunta general, saludar o pedir el dato que falta.', 'ninguno; el texto va en "respuesta"'),
    Accion('ir_a', ir_a, 'Llevar a una pantalla del sistema.', 'destino: ' + '|'.join(DESTINOS)),
    Accion('buscar_productos', buscar_productos, 'Consultar precio, stock o disponibilidad de productos.', 'productos: ["nombre"]'),
    Accion('calcular_superficie', calcular_superficie, 'Calcular solo metros cuadrados, perímetro o volumen, sin materiales.',
           'figuras: [{"nombre","forma":RECTANGULO|CUADRADO|TRIANGULO|CIRCULO|TRAPECIO|ELE|PAREDES,"cantidad","restar":true si se descuenta,"espesor_cm" si pide volumen, '
           'y las medidas en metros: RECTANGULO largo,ancho; CUADRADO lado; TRIANGULO base,altura o lados:[a,b,c]; CIRCULO radio o diametro; TRAPECIO base_mayor,base_menor,altura; '
           'ELE largo,ancho,recorte_largo,recorte_ancho; PAREDES (las 4 paredes de un ambiente) largo,ancho,alto}]'),
    Accion('calcular_obra', calcular_obra, 'Calcular cuántos materiales lleva una obra (paredes, revoque, contrapiso, losa, piso, pintura) con los productos del corralón.',
           'ambientes: [{"nombre","largo","ancho","alto","aberturas":' + _ABERTURAS + ',"trabajos":[PAREDES|REVOQUE_INTERIOR|REVOQUE_EXTERIOR|CONTRAPISO|PISO|PINTURA|PINTURA_TECHO|LOSA],'
           '"contrapiso_cm","losa_cm","manos"}]; elementos (partes sueltas): [{"nombre","tipo":MURO|REVOQUE|CONTRAPISO|HORMIGON|PISO|PINTURA,"largo","alto" si es vertical o "ancho" si es horizontal, '
           'o "superficie_m2","cantidad","aberturas","espesor_cm","caras","manos","aparejo":"tizon" si es pared doble,"desperdicio" en %}]; '
           'materiales (solo los que nombró): {"LADRILLO"|"CEMENTO"|"CAL"|"ARENA"|"PIEDRA"|"HIERRO"|"CERAMICO"|"ADHESIVO"|"PASTINA"|"PINTURA":"nombre"}. '
           'Si agrega algo al último cálculo, mandá todo de nuevo con lo agregado.'),
    Accion('armar_presupuesto', armar_presupuesto, 'Armar un presupuesto o cotización para un cliente, corregir el borrador o cambiar uno guardado.',
           f'cliente, items: {_ITEMS}, fecha_entrega: AAAA-MM-DD, usar_calculo: true para usar los materiales del último cálculo de obra, '
           'presupuesto_id: solo para cambiar uno guardado (items = lo que se agrega o cambia; cantidad 0 = sacar), nuevo: true si pide empezar otro'),
    Accion('ver_presupuestos', ver_presupuestos, 'Buscar presupuestos ya hechos.', 'numero, cliente, estado: abiertos|vendidos'),
    Accion('reponer', reponer, 'Ver qué conviene comprar o reponer según el stock y las ventas.', 'proveedor'),
    Accion('pedir_a_proveedor', pedir_a_proveedor, 'Armar una compra o pedido de mercadería a un proveedor (todavía no llegó), o corregir ese borrador.',
           f'proveedor, items: {_ITEMS} (con "costo" si lo dijo), fecha_esperada: AAAA-MM-DD, reponer: true si pide «lo que falte»'),
    Accion('cargar_factura', cargar_factura, 'Cargar la factura o el remito de mercadería que llegó de un proveedor (foto, PDF o dictada): suma stock y actualiza costos.',
           'proveedor, cuit, comprobante: número, fecha: AAAA-MM-DD, iva_incluido, items: [{"codigo","nombre","cantidad","unidad","costo" unitario}], mantener_margen: true si pide ajustar precios de venta'),
    Accion('recibir_pedido', recibir_pedido, 'Registrar que llegó un pedido ya cargado en Compras, entero o por partes.',
           'compra_id, proveedor, items: solo lo que llegó en distinta cantidad [{"nombre","cantidad"}] (0 = no llegó)'),
    Accion('ver_compras', ver_compras, 'Ver compras pendientes de recibir o ya hechas.', 'estado: pendientes|todas, proveedor'),
    Accion('crear_cliente', crear_cliente, 'Dar de alta un cliente.', 'nombre, apellido, cuit, condicion_fiscal: RI|MT|EX|CF, telefono, mail, direcciones'),
    Accion('ver_cliente', ver_cliente, 'Ver datos, compras y deuda de un cliente.', 'cliente'),
    Accion('ver_deudas', ver_deudas, 'Ver quiénes deben plata (ventas impagas).', 'ninguno'),
    Accion('cambiar_precios', cambiar_precios, 'Subir, bajar o fijar precios de venta o costos.',
           'porcentaje (negativo para bajar) o valor (fijar uno), campo: precio|costo, con_iva: true si el valor es final, productos: ["nombre"] (incluye a todos los que tengan esas palabras), '
           'categoria, proveedor, todos: true solo si lo dice'),
    Accion('resumen_ventas', resumen_ventas, 'Cuánto se vendió, ganancia y lo más vendido.', 'periodo: ' + '|'.join(PERIODOS) + ', o desde y hasta: AAAA-MM-DD'),
    Accion('ver_envios', ver_envios, 'Ver entregas pendientes.', 'fecha: AAAA-MM-DD'),
    Accion('deshacer_precios', deshacer_precios),
)}


def ejecutar(usuario, clave, parametros, respuesta=''):
    """Corre una acción del catálogo. Los errores de datos salen como ErrorPedido, con un texto para la persona."""
    accion = ACCIONES.get(clave)
    if not accion:
        raise ErrorPedido('Eso todavía no lo sé hacer. Puedo armar presupuestos, compras, calcular materiales y consultar stock o ventas.')
    if not puede_accion(usuario, clave):
        raise ErrorPedido('Tu rol no tiene permiso para eso. Pedíselo a gerencia.')
    try:
        return accion.funcion(usuario, parametros if isinstance(parametros, dict) else {}, respuesta)
    except (ErrorMedidas, ErrorCalculo, compras.ErrorCompra) as e:
        raise ErrorPedido(str(e)) from e
