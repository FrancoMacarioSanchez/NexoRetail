"""Lo que Jarvis prepara y la persona confirma. Nada de esto toca stock, precios ni presupuestos hasta el «Sí».

Cada borrador guarda en `datos`: campos (cliente, fecha…), filas (renglones con producto, cantidad y precio) y lo
que necesite su tipo. La tarjeta que ve la persona se arma siempre con los precios y el stock del momento, y al
confirmar el servidor vuelve a validar todo: del navegador solo toma qué producto, cuánto y los campos.
"""
from decimal import Decimal

from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date

from compras import servicios as compras
from compras.models import Compra
from core.roles import puede_accion
from productos.models import Producto, Proveedor
from sales.models import Cliente, Presupuesto
from sales.servicios import reemplazar_detalles

from .buscador import aprender, normalizar
from .comun import UNIDADES, ErrorPedido, boton, decimal, enlace, entero, fmt, pesos, plural, tarjeta
from .models import Borrador

NUEVO = 'nuevo'
FINAL = 'final'  # consumidor final
MAX_FILAS = 200


# ---------------------------------------------------------------- filas

def fila(resultado, cantidad, codigo='', costo=None, nota='', revisar=None, unidad=''):
    """Renglón a partir de un resultado del Buscador."""
    p = resultado.producto
    return {
        'producto_id': p.pk if p else None, 'opciones': [o.pk for o in resultado.opciones],
        'leido': resultado.texto[:255], 'codigo': str(codigo or '')[:50], 'unidad': unidad if unidad in UNIDADES else 'UN',
        'cantidad': str(cantidad), 'costo': str(costo) if costo is not None else None,
        'nota': nota, 'revisar': (not resultado.seguro) if revisar is None else revisar,
    }


def fila_producto(producto, cantidad, costo=None, nota=''):
    return {'producto_id': producto.pk, 'opciones': [producto.pk], 'leido': '', 'codigo': '', 'unidad': '', 'cantidad': str(cantidad),
            'costo': str(costo) if costo is not None else None, 'nota': nota, 'revisar': False}


def _numerar(filas):
    for i, f in enumerate(filas, start=1):
        f['n'] = i
    return filas


def _productos_de(filas):
    ids = {i for f in filas for i in [f['producto_id'], *f['opciones']] if isinstance(i, int)}
    return Producto.objects.in_bulk(ids)


def opcion(p, compra):
    return {'id': p.pk, 'nombre': p.nombre, 'unidad': p.unidad_medida, 'precio': float(p.costo if compra else p.precio),
            'alicuota': 0 if compra else float(p.alicuota), 'stock': float(p.stock_actual)}


def _filas_tarjeta(datos, compra=False, permite_nuevo=False):
    productos, salida = _productos_de(datos['filas']), []
    for f in datos['filas']:
        opciones = [opcion(productos[i], compra) for i in f['opciones'] if i in productos]
        if permite_nuevo and f['leido']:
            opciones.append({'id': NUEVO, 'nombre': f'＋ Crear «{f["leido"]}»', 'unidad': f['unidad'] or 'UN', 'precio': 0, 'alicuota': 0, 'stock': 0})
        p = productos.get(f['producto_id'])
        nota = f['nota']
        if compra and p and not Decimal(f['costo'] or 0):
            nota = ' · '.join(x for x in (nota, f'sin costo: queda {pesos(p.costo, 2)}') if x)
        elif compra and p and p.costo > 0:
            cambio = (Decimal(f['costo']) - p.costo) / p.costo * 100
            if abs(cambio) >= 1:
                nota = ' · '.join(x for x in (nota, f'costo anterior {pesos(p.costo, 2)} ({"+" if cambio > 0 else "−"}{fmt(abs(cambio), 0)} %)') if x)
        salida.append({
            'n': f['n'], 'producto_id': f['producto_id'] if (p or f['producto_id'] == NUEVO) else None, 'leido': f['leido'],
            'cantidad': float(f['cantidad']), 'costo': float(f['costo']) if f['costo'] is not None else None,
            'nota': nota, 'revisar': f['revisar'], 'opciones': opciones,
        })
    return salida


# ---------------------------------------------------------------- tipos de borrador

class Tipo:
    clave = titulo = confirmar_texto = ''
    es_compra = editable = permite_nuevo = False

    def campos(self, datos):
        return []

    def tarjeta(self, b):
        return {
            'id': b.pk, 'tipo': self.clave, 'estado': b.estado, 'titulo': self.titulo_de(b.datos), 'campos': self.campos(b.datos),
            'filas': _filas_tarjeta(b.datos, self.es_compra, self.permite_nuevo) if self.editable else [],
            'editable': self.editable, 'editar_costo': self.es_compra, 'con_iva': not self.es_compra,
            'confirmar': self.confirmar_texto,
        }

    def titulo_de(self, datos):
        return self.titulo

    def confirmar(self, b, usuario):
        raise NotImplementedError

    def resumen(self, b):
        """Lo que se le cuenta a Jarvis del borrador abierto, para poder corregirlo hablando."""
        campos = {}
        for c in self.campos(b.datos):
            valor = c['valor']
            if c['tipo'] == 'opciones':
                valor = next((o['nombre'] for o in c['opciones'] if o['id'] == valor), None)
            campos[c['nombre']] = valor
        filas = b.datos.get('filas', [])[:80]
        productos = _productos_de(filas)
        return {
            'accion': self.accion, 'titulo': self.titulo_de(b.datos), 'campos': campos,
            'items': [{'producto_id': f['producto_id'] if f['producto_id'] != NUEVO else None,
                       'nombre': getattr(productos.get(f['producto_id']), 'nombre', f['leido']), 'cantidad': float(f['cantidad'])} for f in filas],
        }


def _lineas_validas(datos, permite_cero=False):
    """[(producto, cantidad, fila)] con todo elegido, o un error que dice qué falta."""
    productos, lineas = _productos_de(datos['filas']), []
    for f in datos['filas']:
        p = productos.get(f['producto_id'])
        if Decimal(f['cantidad']) <= 0:
            if permite_cero:
                continue
            raise ErrorPedido(f'Falta la cantidad de «{p.nombre if p else f["leido"]}». Completala o sacalo de la lista.')
        if not p and f['producto_id'] != NUEVO:
            raise ErrorPedido(f'Elegí el producto de «{f["leido"] or "renglón " + str(f["n"])}» o sacalo de la lista.')
        lineas.append((p, Decimal(f['cantidad']), f))
    if not lineas:
        raise ErrorPedido('No quedó ningún producto. Agregá al menos uno.')
    return lineas


def _fecha(valor):
    try:
        return parse_date(str(valor or ''))
    except ValueError:
        return None


class PresupuestoBorrador(Tipo):
    clave, accion, titulo, confirmar_texto, editable = 'presupuesto', 'armar_presupuesto', 'Presupuesto', 'Crear presupuesto', True

    def titulo_de(self, datos):
        return f'Presupuesto #{datos["presupuesto_id"]:05d}' if datos.get('presupuesto_id') else self.titulo

    def tarjeta(self, b):
        t = super().tarjeta(b)
        if b.datos.get('presupuesto_id'):
            t['confirmar'] = 'Guardar cambios'
        return t

    def campos(self, datos):
        nombres = {c.pk: str(c) for c in Cliente.objects.filter(pk__in=[i for i in datos['clientes'] if isinstance(i, int)])}
        opciones = [{'id': i, 'nombre': nombres[i]} for i in datos['clientes'] if i in nombres]
        if datos.get('cliente_nuevo'):
            opciones.append({'id': NUEVO, 'nombre': f'＋ Crear cliente «{datos["cliente_nuevo"]}»'})
        opciones.append({'id': FINAL, 'nombre': 'Consumidor final'})
        campos = [
            {'clave': 'cliente', 'nombre': 'Cliente', 'tipo': 'opciones', 'valor': datos['campos'].get('cliente'), 'opciones': opciones},
            {'clave': 'fecha_entrega', 'nombre': 'Entrega', 'tipo': 'fecha', 'valor': datos['campos'].get('fecha_entrega') or ''},
        ]
        if datos.get('proyecto'):
            partes = dict.fromkeys(str(e.get('nombre') or '').split(':')[0].strip() for e in datos['proyecto'].get('elementos', []))
            obra = ', '.join(x for x in partes if x)[:60]
            campos.append({'clave': 'informe', 'nombre': 'Adjuntar el informe de obra' + (f' ({obra})' if obra else ''),
                           'tipo': 'si_no', 'valor': bool(datos['campos'].get('informe', True))})
        return campos

    def _cliente(self, datos):
        elegido = datos['campos'].get('cliente')
        if elegido == NUEVO and datos.get('cliente_nuevo'):
            return Cliente.objects.create(nombre=datos['cliente_nuevo'][:100], condicion_fiscal='CF', cuit='')
        if elegido == FINAL:
            for c in Cliente.objects.filter(condicion_fiscal='CF', nombre__istartswith='consumidor'):
                if normalizar(str(c)) == 'consumidor final':
                    return c
            return Cliente.objects.create(nombre='Consumidor Final', condicion_fiscal='CF', cuit='')
        cliente = Cliente.objects.filter(pk=entero(elegido) or 0).first()
        if not cliente:
            raise ErrorPedido('Elegí el cliente del presupuesto.')
        return cliente

    def confirmar(self, b, usuario):
        datos, juntas = b.datos, {}
        for p, cantidad, _ in _lineas_validas(datos):
            juntas.setdefault(p.pk, [p, Decimal(0)])[1] += cantidad
        cliente = self._cliente(datos)
        pid = datos.get('presupuesto_id')
        if pid:
            presupuesto = Presupuesto.objects.select_for_update().filter(pk=pid).first()
            if not presupuesto:
                raise ErrorPedido(f'El presupuesto #{pid} ya no existe.')
            if hasattr(presupuesto, 'venta_asociada'):
                raise ErrorPedido(f'El presupuesto #{pid} ya se convirtió en venta: no se puede cambiar.')
            presupuesto.cliente = cliente
        else:
            presupuesto = Presupuesto(cliente=cliente, presupuestante=usuario)
        fecha = _fecha(datos['campos'].get('fecha_entrega'))
        if fecha or not pid:
            presupuesto.fecha_entrega = fecha
        if datos.get('proyecto') and datos['campos'].get('informe', True):
            from construccion.views import snapshot_obra
            presupuesto.obra = snapshot_obra(datos['proyecto'])
        presupuesto.save()
        reemplazar_detalles(presupuesto, [tuple(x) for x in juntas.values()])
        enlaces = [enlace(f'Abrir presupuesto #{presupuesto.pk}', reverse('presupuesto_detalle', args=[presupuesto.pk]))]
        if presupuesto.obra:
            enlaces.append(enlace('Informe de obra (PDF)', reverse('obra_informe_presupuesto', args=[presupuesto.pk])))
        falta_cuit = ' Completá su CUIT o DNI antes de facturar.' if datos['campos'].get('cliente') == NUEVO else ''
        verbo = 'Guardé los cambios del' if pid else 'Creé el'
        return tarjeta(f'{verbo} presupuesto #{presupuesto.pk} para {cliente}: {pesos(presupuesto.total, 2)} con IVA.{falta_cuit}', enlaces=enlaces)


def _campo_proveedor(datos, permite_nuevo):
    opciones = [{'id': p.pk, 'nombre': p.nombre} for p in Proveedor.objects.order_by('nombre')]
    if permite_nuevo and datos.get('proveedor_nuevo'):
        opciones.insert(0, {'id': NUEVO, 'nombre': f'＋ Crear proveedor «{datos["proveedor_nuevo"]}»'})
    return {'clave': 'proveedor', 'nombre': 'Proveedor', 'tipo': 'opciones', 'valor': datos['campos'].get('proveedor'), 'opciones': opciones}


def _proveedor(datos):
    elegido = datos['campos'].get('proveedor')
    if elegido == NUEVO and datos.get('proveedor_nuevo'):
        return Proveedor.objects.create(nombre=datos['proveedor_nuevo'][:200], cuit=(datos.get('cuit') or '')[:20])
    proveedor = Proveedor.objects.filter(pk=entero(elegido) or 0).first()
    if not proveedor:
        raise ErrorPedido('Elegí el proveedor.')
    return proveedor


class CompraBorrador(Tipo):
    """Pedido a un proveedor. Al confirmarlo queda pendiente de recibir; el stock no cambia."""
    clave, accion, titulo, confirmar_texto = 'compra', 'pedir_a_proveedor', 'Pedido a proveedor', 'Registrar pedido'
    editable = es_compra = True

    def campos(self, datos):
        return [_campo_proveedor(datos, True),
                {'clave': 'fecha_esperada', 'nombre': 'Para cuándo', 'tipo': 'fecha', 'valor': datos['campos'].get('fecha_esperada') or ''}]

    def confirmar(self, b, usuario):
        lineas = [{'producto_id': p.pk, 'cantidad': c, 'costo': f['costo'] or p.costo} for p, c, f in _lineas_validas(b.datos)]
        compra = compras.crear_compra(_proveedor(b.datos), lineas, usuario, fecha_esperada=_fecha(b.datos['campos'].get('fecha_esperada')))
        return tarjeta(
            f'Registré el pedido #{compra.pk} a {compra.nombre_proveedor}: {plural(len(lineas), "producto")}, {pesos(compra.total)} + IVA. '
            'Desde ahí se lo mandás por WhatsApp. Cuando llegue, avisame y lo sumo al stock.',
            enlaces=[enlace(f'Abrir pedido #{compra.pk}', reverse('compra_detalle', args=[compra.pk]))],
            botones=[boton('Ya llegó', 'recibir_pedido', compra_id=compra.pk)])


class IngresoBorrador(Tipo):
    """Factura o remito leído de una foto o PDF: al confirmarlo suma stock y actualiza costos."""
    clave, accion, titulo, confirmar_texto = 'ingreso', 'cargar_factura', 'Mercadería recibida', 'Sumar al stock'
    editable = es_compra = permite_nuevo = True

    def campos(self, datos):
        salida = [_campo_proveedor(datos, True),
                  {'clave': 'comprobante', 'nombre': 'Factura o remito', 'tipo': 'texto', 'valor': datos['campos'].get('comprobante') or ''}]
        if datos.get('pedidos'):
            salida.append({'clave': 'pedido', 'nombre': 'Corresponde al pedido', 'tipo': 'opciones', 'valor': datos['campos'].get('pedido') or '',
                           'opciones': [{'id': i, 'nombre': f'Pedido #{i}'} for i in datos['pedidos']] + [{'id': '', 'nombre': 'Ninguno'}]})
        salida.append({'clave': 'mantener_margen', 'nombre': 'Si cambió el costo, ajustar el precio de venta para mantener el margen',
                       'tipo': 'si_no', 'valor': bool(datos['campos'].get('mantener_margen'))})
        return salida

    def confirmar(self, b, usuario):
        datos = b.datos
        validas = _lineas_validas(datos)
        proveedor = _proveedor(datos)
        comprobante = str(datos['campos'].get('comprobante') or '').strip()
        repetida = compras.compra_repetida(proveedor, comprobante)
        pedido = Compra.objects.filter(pk=entero(datos['campos'].get('pedido')) or 0, estado__in=Compra.PENDIENTES).first()
        if repetida and (repetida != pedido or pedido.recibida_el):
            raise ErrorPedido(f'Ese comprobante ya está cargado en la compra #{repetida.pk}. Si es otro, cambiale el número.')

        lineas, creados, margen = [], [], None
        for p, cantidad, f in validas:
            costo = Decimal(f['costo'] or 0)
            if p is None:
                margen = margen or compras.margen_habitual()
                codigo = f['codigo'] if f['codigo'] and not Producto.objects.filter(sku=f['codigo']).exists() else None
                p = Producto.objects.create(nombre=f['leido'][:255], sku=codigo, costo=costo,
                                            precio=(costo * margen).quantize(Decimal('0.01')), unidad_medida=f['unidad'] or 'UN')
                creados.append(p)
            elif f['leido']:
                aprender(f['leido'], p)
            lineas.append({'producto_id': p.pk, 'cantidad': cantidad, 'costo': costo})
        if not pedido:
            pedido = compras.crear_compra(proveedor, lineas, usuario, comprobante=comprobante, fecha=_fecha(datos.get('fecha')))
        compra = compras.recibir(pedido, lineas, comprobante, mantener_margen=bool(datos['campos'].get('mantener_margen')))
        avisos = []
        if creados:
            avisos.append(f'Creé {plural(len(creados), "producto nuevo", "productos nuevos")} con el margen habitual del corralón. '
                          'Revisá precio, categoría y unidad: ' + ', '.join(p.nombre for p in creados[:8]) + '.')
        if compra.pendiente:
            avisos.append(f'Del pedido #{compra.pk} todavía falta mercadería: queda pendiente.')
        return tarjeta(f'Listo: sumé {plural(len(lineas), "producto")} al stock (compra #{compra.pk}, {compra.nombre_proveedor}).', avisos=avisos,
                       enlaces=[enlace(f'Ver compra #{compra.pk}', reverse('compra_detalle', args=[compra.pk]))])


class RecepcionBorrador(Tipo):
    """Llegó un pedido que ya estaba registrado."""
    clave, accion, titulo, confirmar_texto = 'recepcion', 'recibir_pedido', 'Recibir pedido', 'Sumar al stock'
    editable = es_compra = True

    def titulo_de(self, datos):
        return f'Recibir pedido #{datos["compra_id"]} · {datos["proveedor"]}'

    def campos(self, datos):
        return [{'clave': 'comprobante', 'nombre': 'Factura o remito', 'tipo': 'texto', 'valor': datos['campos'].get('comprobante') or ''},
                {'clave': 'mantener_margen', 'nombre': 'Si cambió el costo, ajustar el precio de venta para mantener el margen',
                 'tipo': 'si_no', 'valor': bool(datos['campos'].get('mantener_margen'))}]

    def confirmar(self, b, usuario):
        compra = Compra.objects.filter(pk=b.datos['compra_id']).first()
        if not compra:
            raise ErrorPedido('Ese pedido ya no existe.')
        lineas = [{'producto_id': p.pk, 'cantidad': c, 'costo': f['costo'] or 0} for p, c, f in _lineas_validas(b.datos, permite_cero=True)]
        compra = compras.recibir(compra, lineas, str(b.datos['campos'].get('comprobante') or '').strip(),
                                 bool(b.datos['campos'].get('mantener_margen')), version=b.datos['version'])
        resto = ' Todavía falta una parte: el pedido queda pendiente.' if compra.pendiente else ''
        return tarjeta(f'Listo: sumé {plural(len(lineas), "producto")} al stock del pedido #{compra.pk}.{resto}',
                       enlaces=[enlace(f'Ver pedido #{compra.pk}', reverse('compra_detalle', args=[compra.pk]))])


class ClienteBorrador(Tipo):
    clave, accion, titulo, confirmar_texto = 'cliente', 'crear_cliente', 'Cliente nuevo', 'Crear cliente'
    CAMPOS = (('nombre', 'Nombre o razón social'), ('apellido', 'Apellido'), ('cuit', 'CUIT o DNI'), ('telefono', 'Teléfono'),
              ('mail', 'Mail'), ('direcciones', 'Dirección'))

    def campos(self, datos):
        salida = [{'clave': k, 'nombre': n, 'tipo': 'texto', 'valor': datos['campos'].get(k) or ''} for k, n in self.CAMPOS]
        salida.append({'clave': 'condicion_fiscal', 'nombre': 'Condición fiscal', 'tipo': 'opciones', 'valor': datos['campos'].get('condicion_fiscal') or 'CF',
                       'opciones': [{'id': k, 'nombre': n} for k, n in Cliente.CONDICION_FISCAL_CHOICES]})
        return salida

    def confirmar(self, b, usuario):
        from sales.forms import ClienteForm
        form = ClienteForm(b.datos['campos'])
        if not form.is_valid():
            campo, errores = next(iter(form.errors.items()))
            raise ErrorPedido(f'{dict(self.CAMPOS).get(campo, campo)}: {errores[0]}')
        cliente = form.save()
        return tarjeta(f'Creé el cliente {cliente}.', enlaces=[enlace('Ver cliente', reverse('cliente_detalle', args=[cliente.pk]))])


class PreciosBorrador(Tipo):
    clave, accion, titulo, confirmar_texto = 'precios', 'cambiar_precios', 'Cambio de precios', 'Aplicar precios'

    def titulo_de(self, datos):
        cuantos = plural(len(datos['cambios']), 'producto')
        if datos['porcentaje'] is None:
            return f'Precio nuevo · {cuantos}'
        n = Decimal(datos['porcentaje'])
        return f'{"+" if n > 0 else "−"}{fmt(abs(n))} % · {cuantos}'

    def tarjeta(self, b):
        t = super().tarjeta(b)
        nombres = dict(Producto.objects.filter(pk__in=[c['id'] for c in b.datos['cambios'][:40]]).values_list('pk', 'nombre'))
        t['tabla'] = {
            'columnas': ['Producto', 'Antes', 'Después'],
            'filas': [[nombres.get(c['id'], '—'), pesos(c['antes'], 2), pesos(c['despues'], 2)] for c in b.datos['cambios'][:40]],
            'nota': f'y {plural(len(b.datos["cambios"]) - 40, "producto")} más' if len(b.datos['cambios']) > 40 else 'Precios sin IVA.',
        }
        return t

    def confirmar(self, b, usuario):
        campo = b.datos['campo']
        productos = Producto.objects.select_for_update().order_by('pk').in_bulk([c['id'] for c in b.datos['cambios']])
        tocados = []
        for c in b.datos['cambios']:
            p = productos.get(c['id'])
            if p and getattr(p, campo) == Decimal(c['antes']):  # si alguien lo cambió mientras tanto, no se pisa
                setattr(p, campo, Decimal(c['despues']))
                tocados.append(p)
        Producto.objects.bulk_update(tocados, [campo])
        salteados = len(b.datos['cambios']) - len(tocados)
        return tarjeta(f'Actualicé {"el costo" if campo == "costo" else "el precio"} de {plural(len(tocados), "producto")}.',
                       avisos=[f'{plural(salteados, "producto")} no se tocaron porque cambiaron mientras tanto.'] if salteados else [],
                       botones=[boton('Deshacer', 'deshacer_precios', borrador_id=b.pk)] if tocados else [])


BORRADORES = {t.clave: t for t in (PresupuestoBorrador(), CompraBorrador(), IngresoBorrador(), RecepcionBorrador(), ClienteBorrador(), PreciosBorrador())}


# ---------------------------------------------------------------- ciclo de vida

def abierto(usuario):
    return Borrador.objects.filter(usuario=usuario, estado=Borrador.ABIERTO).first()


@transaction.atomic
def crear(usuario, tipo, **datos):
    """Un borrador abierto por persona: el nuevo reemplaza al anterior."""
    Borrador.objects.filter(usuario=usuario, estado=Borrador.ABIERTO).update(estado=Borrador.DESCARTADO, resuelto=timezone.now())
    datos.setdefault('campos', {})
    if 'filas' in datos:
        if len(datos['filas']) > MAX_FILAS:
            raise ErrorPedido(f'Son muchos renglones: puedo manejar hasta {MAX_FILAS} por vez.')
        _numerar(datos['filas'])
    return Borrador.objects.create(usuario=usuario, tipo=tipo, datos=datos)


def como_tarjeta(b):
    return BORRADORES[b.tipo].tarjeta(b)


def aplicar_cambios(b, cambios):
    """Pasa al borrador lo que la persona tocó en la tarjeta: productos, cantidades, costos y campos."""
    if not isinstance(cambios, dict):
        return b
    tipo, datos = BORRADORES[b.tipo], b.datos
    campos = cambios.get('campos')
    if isinstance(campos, dict):
        for c in tipo.campos(datos):
            if c['clave'] not in campos:
                continue
            valor = campos[c['clave']]
            if c['tipo'] == 'si_no':
                valor = valor is True
            elif c['tipo'] == 'opciones':
                valor = next((o['id'] for o in c['opciones'] if str(o['id']) == str(valor)), None)
            else:
                valor = str(valor or '').strip()[:300]
            datos['campos'][c['clave']] = valor
    filas = cambios.get('filas')
    if isinstance(filas, list) and tipo.editable:
        filas = [f for f in filas[:MAX_FILAS] if isinstance(f, dict)]
        nuevas = {f.get('n'): f for f in filas}
        existen = Producto.objects.in_bulk([i for i in (entero(f.get('producto_id')) for f in filas) if i])
        quedan = []
        for f in datos['filas']:
            cambio = nuevas.get(f['n'])
            if cambio is None:  # la sacó
                continue
            elegido = cambio.get('producto_id')
            if elegido != f['producto_id'] and (elegido in existen or (elegido == NUEVO and tipo.permite_nuevo and f['leido'])):
                f.update(producto_id=elegido, revisar=False, nota='')
                if elegido != NUEVO and elegido not in f['opciones']:  # lo buscó a mano
                    f['opciones'].insert(0, elegido)
            f['cantidad'] = str(decimal(cambio.get('cantidad'), Decimal(0)))
            if tipo.es_compra and cambio.get('costo') is not None:
                f['costo'] = str(decimal(cambio.get('costo'), Decimal(0)))  # vacío = no cambia el que tiene el producto
            quedan.append(f)
        conocidas = {f['n'] for f in datos['filas']}
        for cambio in filas:  # las que agregó: conservan el número que les puso el chat, para reconocerlas después
            p, n = existen.get(entero(cambio.get('producto_id'))), entero(cambio.get('n'))
            if p and n and n not in conocidas and len(quedan) < MAX_FILAS:
                costo = decimal(cambio.get('costo'), Decimal(0)) if tipo.es_compra else None
                quedan.append({**fila_producto(p, decimal(cambio.get('cantidad'), Decimal(0)), costo), 'n': n})
                conocidas.add(n)
        datos['filas'] = quedan
    b.save(update_fields=['datos'])
    return b


def _tomar(usuario, borrador_id):
    b = Borrador.objects.select_for_update().filter(usuario=usuario, pk=entero(borrador_id) or 0).first()
    if not b:
        raise ErrorPedido('No encontré ese borrador. Pedímelo de nuevo.')
    if b.estado == Borrador.HECHO:
        raise ErrorPedido('Eso ya está hecho.')
    if b.estado == Borrador.DESCARTADO:
        raise ErrorPedido('Ese borrador ya no vale: lo reemplazaste por otro o lo cancelaste.')
    return b


@transaction.atomic
def confirmar(usuario, borrador_id, cambios):
    """Una sola vez: la fila queda bloqueada y, si algo falla, no se guarda nada y se puede corregir."""
    b = _tomar(usuario, borrador_id)
    if not puede_accion(usuario, BORRADORES[b.tipo].accion):
        raise ErrorPedido('Tu rol no tiene permiso para confirmar esto. Pedíselo a gerencia.')
    aplicar_cambios(b, cambios)
    try:
        resultado = BORRADORES[b.tipo].confirmar(b, usuario)
    except compras.ErrorCompra as e:
        raise ErrorPedido(str(e)) from e
    b.estado, b.resuelto = Borrador.HECHO, timezone.now()
    b.save(update_fields=['estado', 'resuelto'])
    return resultado


@transaction.atomic
def descartar(usuario, borrador_id):
    b = _tomar(usuario, borrador_id)
    b.estado, b.resuelto = Borrador.DESCARTADO, timezone.now()
    b.save(update_fields=['estado', 'resuelto'])


@transaction.atomic
def deshacer_precios(usuario, borrador_id):
    b = Borrador.objects.select_for_update().filter(usuario=usuario, pk=entero(borrador_id) or 0, tipo='precios', estado=Borrador.HECHO).first()
    if not b or b.datos.get('deshecho'):
        raise ErrorPedido('Ese cambio de precios ya se deshizo o no es tuyo.')
    campo = b.datos['campo']
    productos = Producto.objects.select_for_update().order_by('pk').in_bulk([c['id'] for c in b.datos['cambios']])
    vueltos = []
    for c in b.datos['cambios']:
        p = productos.get(c['id'])
        if p and getattr(p, campo) == Decimal(c['despues']):
            setattr(p, campo, Decimal(c['antes']))
            vueltos.append(p)
    Producto.objects.bulk_update(vueltos, [campo])
    b.datos['deshecho'] = True
    b.save(update_fields=['datos'])
    return tarjeta(f'Listo: {plural(len(vueltos), "producto volvió", "productos volvieron")} a su valor anterior.')
