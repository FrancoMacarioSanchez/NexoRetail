import json
from datetime import timedelta
from decimal import Decimal as D
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from compras.models import Compra
from compras.servicios import crear_compra
from core.jarvis import JarvisError
from productos.models import Categoria, Producto, Proveedor
from sales.models import Cliente, MedioPago, Presupuesto, Venta

from . import borradores
from .acciones import ACCIONES, DESTINOS, ejecutar
from .buscador import Buscador, aprender, buscar_por_nombre, normalizar
from .comun import ErrorPedido, convertir_cantidad, decimal
from .contexto import armar
from .models import Borrador, Mensaje, NombreAprendido
from .obra import ErrorMedidas, armar_elementos, calcular_superficies

CATALOGO = [  # nombre, precio, unidad, stock, datos de obra
    ('Ladrillo hueco 8x18x33', 620, 'UN', 5000, {'rol_construccion': 'LADRILLO', 'largo_cm': 33, 'ancho_cm': 8, 'alto_cm': 18}),
    ('Ladrillo hueco 12x18x33', 820, 'UN', 3000, {'rol_construccion': 'LADRILLO', 'largo_cm': 33, 'ancho_cm': 12, 'alto_cm': 18}),
    ('Ladrillo hueco 18x18x33', 1150, 'UN', 2000, {'rol_construccion': 'LADRILLO', 'largo_cm': 33, 'ancho_cm': 18, 'alto_cm': 18}),
    ('Cemento portland 50 kg', 9800, 'BOL', 400, {'rol_construccion': 'CEMENTO', 'contenido_por_unidad': 50}),
    ('Cemento de albañilería 40 kg', 7100, 'BOL', 900, {'rol_construccion': 'CEMENTO', 'contenido_por_unidad': 40}),
    ('Cal hidráulica 25 kg', 4200, 'BOL', 300, {'rol_construccion': 'CAL', 'contenido_por_unidad': 25}),
    ('Arena gruesa a granel', 38000, 'M3', 60, {'rol_construccion': 'ARENA'}),
    ('Cascote a granel', 18000, 'M3', 40, {'rol_construccion': 'PIEDRA'}),
    ('Hierro aletado 8 mm x 12 m', 9900, 'UN', 200, {'rol_construccion': 'HIERRO', 'peso_kg': D('4.74')}),
    ('Hierro aletado 10 mm x 12 m', 14900, 'UN', 200, {'rol_construccion': 'HIERRO', 'peso_kg': D('7.4')}),
    ('Porcelanato 60x60 símil cemento (caja 1,44 m²)', 33500, 'UN', 80, {'rol_construccion': 'CERAMICO', 'rendimiento_m2': D('1.44')}),
    ('Cerámico pared 30x60 blanco (caja 1,62 m²)', 16500, 'UN', 90, {'rol_construccion': 'CERAMICO', 'rendimiento_m2': D('1.62')}),
    ('Pegamento cerámico 30 kg', 8200, 'BOL', 90, {'rol_construccion': 'ADHESIVO', 'rendimiento_m2': 6}),
    ('Pegamento porcelanato 30 kg', 15200, 'BOL', 70, {'rol_construccion': 'ADHESIVO', 'rendimiento_m2': 5}),
    ('Látex interior blanco 20 L', 62000, 'UN', 30, {'rol_construccion': 'PINTURA', 'rendimiento_m2': 200, 'contenido_por_unidad': 20}),
    ('Caño PVC 110 mm x 4 m', 12000, 'UN', 45, {}),
]


class CuentasTests(SimpleTestCase):
    """Medidas y conversiones: lo que no puede fallar."""

    def test_figuras(self):
        casos = [({'largo': 5, 'ancho': 4}, 20), ({'forma': 'CUADRADO', 'lado': '3,5'}, 12.25), ({'forma': 'TRIANGULO', 'base': 6, 'altura': 3}, 9),
                 ({'forma': 'TRIANGULO', 'lados': [3, 4, 5]}, 6), ({'forma': 'CIRCULO', 'diametro': 2}, 3.14159), ({'forma': 'CIRCULO', 'radio': 1}, 3.14159),
                 ({'forma': 'TRAPECIO', 'base_mayor': 6, 'base_menor': 4, 'altura': 3}, 15), ({'forma': 'PAREDES', 'largo': 4, 'ancho': 3, 'alto': 2.5}, 35),
                 ({'forma': 'ELE', 'largo': 6, 'ancho': 5, 'recorte_largo': 2, 'recorte_ancho': 3}, 24)]
        for figura, m2 in casos:
            self.assertAlmostEqual(calcular_superficies([figura])['total'], m2, places=4, msg=figura)

    def test_suma_resta_cantidad_y_volumen(self):
        r = calcular_superficies([{'largo': 5, 'ancho': 4, 'cantidad': 2, 'espesor_cm': 10}, {'largo': 2, 'ancho': 1, 'restar': True, 'espesor_cm': 10}])
        self.assertAlmostEqual(r['total'], 38)
        self.assertAlmostEqual(r['volumen'], 3.8)

    def test_medidas_imposibles(self):
        for figuras in ([], None, 'x', [{'largo': 5}], [{'forma': 'TRIANGULO', 'lados': [1, 1, 9]}], [{'largo': 20000, 'ancho': 1}],
                        [{'forma': 'ELE', 'largo': 3, 'ancho': 3, 'recorte_largo': 4, 'recorte_ancho': 1}], [{'largo': 1, 'ancho': 1, 'restar': True}]):
            with self.assertRaises(ErrorMedidas, msg=figuras):
                calcular_superficies(figuras)

    def test_ambiente_descuenta_aberturas_en_cada_trabajo(self):
        ambiente = {'nombre': 'Pieza', 'largo': 4, 'ancho': 3, 'aberturas': [{'tipo': 'PUERTA'}, {'tipo': 'VENTANA', 'cantidad': 2}],
                    'trabajos': ['PAREDES', 'REVOQUE_INTERIOR', 'REVOQUE_EXTERIOR', 'PISO', 'LOSA']}
        elementos, avisos = armar_elementos([ambiente], None, {'LADRILLO': 7})
        self.assertEqual([e['tipo'] for e in elementos], ['MURO', 'REVOQUE', 'PISO', 'HORMIGON'])
        muro, revoque = elementos[:2]
        self.assertEqual((muro['largo'], muro['alto'], muro['ladrillo_id'], len(muro['aberturas'])), (14, 2.6, 7, 3))
        self.assertEqual(revoque['caras'], '2')
        x = 0
        for a in muro['aberturas']:  # sin pisarse y adentro de la pared
            self.assertGreaterEqual(a['x'], x)
            x = a['x'] + a['ancho']
        self.assertLessEqual(x, 14)
        self.assertEqual(avisos, [])

    def test_aberturas_que_no_entran_se_avisan(self):
        elementos, avisos = armar_elementos(None, [{'tipo': 'MURO', 'largo': 1, 'alto': 2, 'aberturas': [{'tipo': 'PORTON'}]}], {})
        self.assertEqual(elementos[0]['aberturas'], [])
        self.assertIn('no entran', avisos[0])

    def test_pide_lo_que_falta(self):
        for args in ((None, None), ([{'largo': 4, 'ancho': 3}], None), (None, [{'tipo': 'TECHO', 'largo': 1, 'ancho': 1}]), (None, [{'tipo': 'MURO'}])):
            with self.assertRaises(ErrorMedidas):
                armar_elementos(*args, {})

    def test_numeros_escritos_a_la_argentina(self):
        for texto, n in (('1.234,50', '1234.50'), ('$ 9.800,00', '9800'), ('12.5', '12.5'), (7, '7'), ('', None), ('abc', None), (-3, None), ('NaN', None), (True, None)):
            self.assertEqual(decimal(texto), D(n) if n else None, msg=texto)

    def test_convertir_a_unidad_de_venta(self):
        cemento = Producto(nombre='Cemento', unidad_medida='BOL', rol_construccion='CEMENTO', contenido_por_unidad=D(50))
        hierro = Producto(nombre='Hierro', unidad_medida='UN', rol_construccion='HIERRO', peso_kg=D('4.74'))
        piso = Producto(nombre='Piso', unidad_medida='UN', rol_construccion='CERAMICO', rendimiento_m2=D('1.44'))
        ladrillo = Producto(nombre='Hueco', unidad_medida='UN', rol_construccion='LADRILLO', largo_cm=33, ancho_cm=12, alto_cm=18)
        for producto, cantidad, unidad, espera in ((cemento, 120, 'KG', 3), (hierro, 500, 'KG', 106), (piso, 30, 'M2', 21), (cemento, 7, 'UN', 7),
                                                   (ladrillo, 10, 'M2', 157), (cemento, 5, None, 5)):
            n, _, revisar = convertir_cantidad(producto, D(cantidad), unidad)
            self.assertEqual((n, revisar), (D(espera), False), msg=producto.nombre)
        self.assertEqual(convertir_cantidad(Producto(nombre='Clavo', unidad_medida='UN'), D(2), 'KG')[::2], (D(2), True))


@override_settings(JARVIS_API_KEY='x')
class Base(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser('mostrador', password='x')
        self.proveedor = Proveedor.objects.create(nombre='Ladrillera del Oeste S.A.', cuit='30-71111111-8')
        self.p = {}
        for i, (nombre, precio, unidad, stock, obra) in enumerate(CATALOGO, start=1):
            self.p[nombre.split(' (')[0]] = Producto.objects.create(
                sku=f'NX{i:03d}', nombre=nombre, precio=D(precio), costo=D(precio) / 2, unidad_medida=unidad, stock_actual=stock, **obra)
        self.hueco = self.p['Ladrillo hueco 12x18x33']
        self.cemento = self.p['Cemento portland 50 kg']

    def hacer(self, accion, **p):
        return ejecutar(self.usuario, accion, p)

    def confirmar(self, r, **cambios):
        return borradores.confirmar(self.usuario, r['borrador'].pk, cambios)


class BuscadorTests(Base):
    def test_como_habla_la_gente(self):
        b = Buscador()
        for texto, nombre in (('hueco del 12', 'Ladrillo hueco 12x18x33'), ('LAD. HUECO 12X18X33', 'Ladrillo hueco 12x18x33'), ('ladrillos huecos 8 x 18 x 33', 'Ladrillo hueco 8x18x33'),
                              ('cemento x 50', 'Cemento portland 50 kg'), ('hierro del 8', 'Hierro aletado 8 mm x 12 m'), ('varilla 10mm', 'Hierro aletado 10 mm x 12 m'),
                              ('caño de 110', 'Caño PVC 110 mm x 4 m'), ('latex blanco 20lts', 'Látex interior blanco 20 L'), ('NX004', 'Cemento portland 50 kg')):
            r = b.buscar(texto)
            self.assertEqual((r.producto and r.producto.nombre, r.seguro), (nombre, True), msg=texto)

    def test_ante_la_duda_ofrece_opciones(self):
        b = Buscador()
        for texto in ('cemento', 'hueco', 'cemento loma negra', 'pegamento', 'ladriyo hueco'):
            r = b.buscar(texto)
            self.assertFalse(r.seguro, msg=texto)
            self.assertGreater(len(r.opciones), 1, msg=texto)
        self.assertEqual(b.buscar('cemento').producto, self.cemento)  # y no el porcelanato símil cemento

    def test_lo_que_no_existe(self):
        for texto in ('zapallo', 'cohete 8 mm', '', '8'):
            self.assertFalse(Buscador().buscar(texto).seguro, msg=texto)
        self.assertIsNone(Buscador().buscar('zapallo').producto)

    def test_aprende_como_lo_llama_el_proveedor(self):
        aprender('CPN-40 GRANEL ESPECIAL', self.cemento)
        r = Buscador().buscar('cpn 40 granel especial')
        self.assertEqual((r.producto, r.seguro), (self.cemento, True))
        aprender(self.cemento.nombre, self.cemento)
        self.assertEqual(NombreAprendido.objects.count(), 1)  # su propio nombre no hace falta

    def test_personas(self):
        filas = [(1, 'Juan Pereyra'), (2, 'Construcciones Pérez SRL'), (3, 'Ana Suárez')]
        self.assertEqual(buscar_por_nombre(filas, 'perez'), [2])
        self.assertEqual(buscar_por_nombre(filas, 'juan pereira'), [1])
        self.assertEqual(buscar_por_nombre(filas, 'López'), [])
        self.assertEqual(normalizar('Ñandú 12X18x33'), 'nandu 12 18 33')


class PresupuestoTests(Base):
    def test_no_guarda_nada_hasta_confirmar(self):
        r = self.hacer('armar_presupuesto', cliente='Obras Norte', items=[{'nombre': 'hueco del 12', 'cantidad': 500}, {'nombre': 'cemento portland', 'cantidad': 1000, 'unidad': 'KG'}])
        self.assertEqual((Presupuesto.objects.count(), Cliente.objects.count()), (0, 0))
        self.confirmar(r)
        x = Presupuesto.objects.get()
        self.assertEqual((str(x.cliente), x.presupuestante), ('Obras Norte', self.usuario))
        self.assertEqual({d.producto: d.cantidad for d in x.detalles.all()}, {self.hueco: 500, self.cemento: 20})
        neto = 500 * D(820) + 20 * D(9800)
        self.assertEqual((x.total, x.costo_total), (neto * D('1.21'), neto / 2))

    def test_se_confirma_una_sola_vez(self):
        r = self.hacer('armar_presupuesto', items=[{'nombre': 'hueco del 12', 'cantidad': 1}])
        self.confirmar(r)
        with self.assertRaisesMessage(ErrorPedido, 'ya está hecho'):
            self.confirmar(r)
        self.assertEqual(Presupuesto.objects.count(), 1)
        self.assertEqual(str(Presupuesto.objects.get().cliente), 'Consumidor Final')

    def test_otro_usuario_no_lo_puede_confirmar(self):
        r = self.hacer('armar_presupuesto', items=[{'nombre': 'hueco del 12', 'cantidad': 1}])
        otro = get_user_model().objects.create_superuser('otro', password='x')
        with self.assertRaisesMessage(ErrorPedido, 'No encontré ese borrador'):
            borradores.confirmar(otro, r['borrador'].pk, {})

    def test_producto_desconocido_frena_la_confirmacion(self):
        r = self.hacer('armar_presupuesto', items=[{'nombre': 'hueco del 12', 'cantidad': 1}, {'nombre': 'zapallo', 'cantidad': 2}])
        self.assertIn('No encontré 1 producto', ' '.join(r['avisos']))
        with self.assertRaisesMessage(ErrorPedido, 'zapallo'):
            self.confirmar(r)
        self.assertEqual((Presupuesto.objects.count(), Borrador.objects.get().estado), (0, 'ABIERTO'))
        filas = borradores.como_tarjeta(r['borrador'])['filas']
        self.confirmar(r, filas=filas[:1])  # lo sacó de la lista
        self.assertEqual(Presupuesto.objects.get().detalles.count(), 1)

    def test_ediciones_de_la_tarjeta(self):
        r = self.hacer('armar_presupuesto', items=[{'nombre': 'hueco del 12', 'cantidad': 10}, {'nombre': 'zapallo', 'cantidad': 2}])
        filas = [{'n': 1, 'producto_id': self.p['Ladrillo hueco 18x18x33'].pk, 'cantidad': '25'}, {'n': 2, 'producto_id': self.cemento.pk, 'cantidad': 3},
                 {'n': 3, 'producto_id': self.p['Caño PVC 110 mm x 4 m'].pk, 'cantidad': 4}, {'n': 4, 'producto_id': 999999, 'cantidad': 4}]
        self.confirmar(r, filas=filas, campos={'cliente': 'final', 'fecha_entrega': '2027-01-15', 'inventado': 1})
        x = Presupuesto.objects.get()
        self.assertEqual({d.producto.nombre: int(d.cantidad) for d in x.detalles.all()},
                         {'Ladrillo hueco 18x18x33': 25, 'Cemento portland 50 kg': 3, 'Caño PVC 110 mm x 4 m': 4})
        self.assertEqual(x.fecha_entrega.isoformat(), '2027-01-15')

    def test_el_precio_lo_pone_el_servidor(self):
        r = self.hacer('armar_presupuesto', items=[{'nombre': 'hueco del 12', 'cantidad': 1}])
        Producto.objects.filter(pk=self.hueco.pk).update(precio=D(900))
        self.confirmar(r, filas=[{'n': 1, 'producto_id': self.hueco.pk, 'cantidad': 1, 'costo': 1, 'precio': 1}])
        self.assertEqual(Presupuesto.objects.get().total, D('1089.00'))

    def test_cantidad_en_cero_se_avisa(self):
        r = self.hacer('armar_presupuesto', items=[{'nombre': 'hueco del 12', 'cantidad': 1}])
        with self.assertRaisesMessage(ErrorPedido, 'Falta la cantidad'):
            self.confirmar(r, filas=[{'n': 1, 'producto_id': self.hueco.pk, 'cantidad': ''}])
        with self.assertRaisesMessage(ErrorPedido, 'Falta la cantidad'):  # tampoco en uno agregado a mano
            self.confirmar(r, filas=[{'n': 1, 'producto_id': self.hueco.pk, 'cantidad': 1}, {'n': 2, 'producto_id': self.cemento.pk, 'cantidad': ''}])

    def test_corregir_hablando_conserva_el_cliente(self):
        self.hacer('armar_presupuesto', cliente='Obras Norte', items=[{'nombre': 'hueco del 12', 'cantidad': 1}])
        r = self.hacer('armar_presupuesto', items=[{'producto_id': self.hueco.pk, 'nombre': self.hueco.nombre, 'cantidad': 20}])
        self.assertEqual(Borrador.objects.filter(estado='ABIERTO').count(), 1)
        self.confirmar(r)
        self.assertEqual(str(Presupuesto.objects.get().cliente), 'Obras Norte')
        r = self.hacer('armar_presupuesto', items=[{'nombre': 'hueco del 12', 'cantidad': 1}])
        self.assertEqual(r['borrador'].datos['campos']['cliente'], 'final')  # el anterior ya se cerró

    def test_clientes_parecidos_hay_que_elegir(self):
        a, b = (Cliente.objects.create(nombre='Juan', apellido=x, cuit='1') for x in ('Pérez', 'Pereyra'))
        r = self.hacer('armar_presupuesto', cliente='Juan', items=[{'nombre': 'hueco del 12', 'cantidad': 1}])
        with self.assertRaisesMessage(ErrorPedido, 'Elegí el cliente'):
            self.confirmar(r)
        self.confirmar(r, campos={'cliente': b.pk})
        self.assertEqual(Presupuesto.objects.get().cliente, b)
        r = self.hacer('armar_presupuesto', cliente='juan perez', items=[{'nombre': 'hueco del 12', 'cantidad': 1}])
        self.assertEqual(r['borrador'].datos['campos']['cliente'], a.pk)

    def test_cambiar_uno_guardado(self):
        self.confirmar(self.hacer('armar_presupuesto', cliente='Obras Norte', items=[{'nombre': 'hueco del 12', 'cantidad': 100}, {'nombre': 'cemento portland', 'cantidad': 5}]))
        x = Presupuesto.objects.get()
        r = self.hacer('armar_presupuesto', presupuesto_id=x.pk, items=[{'nombre': 'cemento portland', 'cantidad': 0}, {'nombre': 'hierro del 8', 'cantidad': 6}])
        self.confirmar(r)
        x.refresh_from_db()
        self.assertEqual({d.producto.nombre: int(d.cantidad) for d in x.detalles.all()}, {'Ladrillo hueco 12x18x33': 100, 'Hierro aletado 8 mm x 12 m': 6})
        self.assertEqual((Presupuesto.objects.count(), str(x.cliente)), (1, 'Obras Norte'))
        Venta.objects.create(presupuesto=x, vendedor=self.usuario, tipo_factura='X', receptor='x', medio_pago=MedioPago.objects.create(nombre='Efvo'), totales=1)
        with self.assertRaisesMessage(ErrorPedido, 'ya se convirtió en venta'):
            self.hacer('armar_presupuesto', presupuesto_id=x.pk)

    def test_ver_presupuestos(self):
        self.confirmar(self.hacer('armar_presupuesto', cliente='Obras Norte', items=[{'nombre': 'hueco del 12', 'cantidad': 1}]))
        self.assertEqual(len(self.hacer('ver_presupuestos', cliente='obras')['tabla']['filas']), 1)
        with self.assertRaises(ErrorPedido):
            self.hacer('ver_presupuestos', estado='vendidos')


class ObraTests(Base):
    PIEZA = {'nombre': 'Pieza', 'largo': 4, 'ancho': 3, 'aberturas': [{'tipo': 'PUERTA'}], 'trabajos': ['PAREDES', 'CONTRAPISO', 'PISO']}

    def test_calcula_y_pasa_a_presupuesto(self):
        r = self.hacer('calcular_obra', ambientes=[self.PIEZA], materiales={'LADRILLO': 'hueco del 18'})
        self.assertEqual(r['medidas'][0]['valor'], '34,76 m²')  # 14 x 2,60 - 0,80 x 2,05
        nombres = [f[0] for f in r['tabla']['filas']]
        self.assertIn('Ladrillo hueco 18x18x33', nombres)
        self.assertIn('Cemento portland 50 kg', nombres)       # el de albañilería tiene más stock, pero no va por defecto
        self.assertIn('Pegamento porcelanato 30 kg', nombres)  # va con el porcelanato
        self.assertNotIn('Cerámico pared 30x60 blanco (caja 1,62 m²)', nombres)
        self.confirmar(self.hacer('armar_presupuesto', usar_calculo=True, cliente='Obras Norte'))
        x = Presupuesto.objects.get()
        self.assertEqual(x.detalles.get(producto__nombre='Ladrillo hueco 18x18x33').cantidad, 543)  # 34,76 m² × 14,86 × 1,05
        self.assertEqual(len(x.obra['proyecto']['elementos']), 3)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse('obra_informe_presupuesto', args=[x.pk])).status_code, 200)
        self.assertEqual(x.total, x.subtotal_neto + sum(decimal(v) for v in x.iva_total_discriminado.values()))

    def test_el_informe_de_obra_se_puede_sacar(self):
        self.hacer('calcular_obra', ambientes=[self.PIEZA])
        r = self.hacer('armar_presupuesto', usar_calculo=True, cliente='Obras Norte')
        campo = borradores.como_tarjeta(r['borrador'])['campos'][-1]
        self.assertEqual((campo['clave'], campo['nombre'], campo['valor']), ('informe', 'Adjuntar el informe de obra (Pieza)', True))
        self.confirmar(r, campos={'informe': False})
        self.assertIsNone(Presupuesto.objects.get().obra)

    def test_si_cambia_todo_ya_no_es_esa_obra(self):
        self.hacer('calcular_obra', ambientes=[self.PIEZA])
        self.hacer('armar_presupuesto', usar_calculo=True, cliente='Obras Norte')
        r = self.hacer('armar_presupuesto', items=[{'nombre': 'hierro del 8', 'cantidad': 10}])
        self.assertNotIn('informe', [c['clave'] for c in borradores.como_tarjeta(r['borrador'])['campos']])

    def test_por_superficie(self):
        r = self.hacer('calcular_obra', elementos=[{'tipo': 'PISO', 'superficie_m2': 20}])
        self.assertEqual(r['medidas'][0]['valor'], '20 m²')
        self.assertEqual(r['tabla']['filas'][0][1]['texto'], '16 un.')  # 22 m² ÷ 1,44

    def test_avisa_supuestos_y_materiales_que_no_encuentra(self):
        r = self.hacer('calcular_obra', elementos=[{'tipo': 'MURO', 'largo': 5}], materiales={'LADRILLO': 'zapallo'})
        avisos = ' '.join(r['avisos'])
        self.assertIn('usé 2,6 m', avisos)
        self.assertIn('No encontré «zapallo»', avisos)

    def test_sin_calculo_previo(self):
        with self.assertRaisesMessage(ErrorPedido, 'no calculamos ninguna obra'):
            self.hacer('armar_presupuesto', usar_calculo=True)

    def test_sin_productos_de_obra(self):
        Producto.objects.update(rol_construccion='')
        with self.assertRaisesMessage(ErrorPedido, 'Uso en obra'):
            self.hacer('calcular_obra', ambientes=[self.PIEZA])

    def test_superficie_ofrece_seguir(self):
        r = self.hacer('calcular_superficie', figuras=[{'nombre': 'Living', 'largo': 5, 'ancho': 4}])
        self.assertEqual(r['respuesta'], 'Son 20 m².')
        for b in r['botones']:  # cada botón tiene que funcionar tal como sale
            self.assertTrue(ejecutar(self.usuario, b['accion'], b['parametros'])['tabla'])


class ComprasTests(Base):
    FACTURA = {'proveedor': 'LADRILLERA DEL OESTE SA', 'cuit': '30711111118', 'comprobante': 'A-0003-00012345', 'items': [
        {'codigo': 'X1', 'nombre': 'LAD HUECO 12X18X33', 'cantidad': 1000, 'unidad': 'UN', 'costo': '450,00'},
        {'codigo': 'X2', 'nombre': 'MEMBRANA ASFALTICA 4MM', 'cantidad': 10, 'unidad': 'UN', 'costo': 30000}]}

    def test_factura_suma_stock_costo_y_crea_lo_nuevo(self):
        r = self.hacer('cargar_factura', **self.FACTURA)
        self.hueco.refresh_from_db()
        self.assertEqual(self.hueco.stock_actual, 3000)
        self.confirmar(r)
        self.hueco.refresh_from_db()
        self.assertEqual((self.hueco.stock_actual, self.hueco.costo, self.hueco.precio), (4000, 450, 820))
        nuevo = Producto.objects.get(nombre='MEMBRANA ASFALTICA 4MM')
        self.assertEqual((nuevo.stock_actual, nuevo.costo, nuevo.precio, nuevo.sku), (10, 30000, 60000, 'X2'))  # margen habitual: el doble
        compra = Compra.objects.get()
        self.assertEqual((compra.proveedor, compra.estado, compra.comprobante), (self.proveedor, Compra.RECIBIDA, 'A-0003-00012345'))
        self.assertTrue(Buscador().buscar('LAD HUECO 12X18X33').seguro)
        self.assertTrue(NombreAprendido.objects.filter(producto=self.hueco).exists())

    def test_remito_sin_costo_no_toca_el_costo(self):
        r = self.hacer('cargar_factura', proveedor='Ladrillera del Oeste', items=[{'nombre': 'LAD HUECO 12X18X33', 'cantidad': 10}])
        antes = self.hueco.costo
        self.assertIn('sin costo: queda', borradores.como_tarjeta(r['borrador'])['filas'][0]['nota'])
        self.confirmar(r, filas=[{'n': 1, 'producto_id': self.hueco.pk, 'cantidad': 10, 'costo': ''}, {'n': 2, 'producto_id': self.cemento.pk, 'cantidad': 5, 'costo': ''}])
        self.hueco.refresh_from_db()
        costo_cemento, self.cemento = self.cemento.costo, Producto.objects.get(pk=self.cemento.pk)
        self.assertEqual((self.hueco.stock_actual, self.hueco.costo, self.cemento.costo), (3010, antes, costo_cemento))

    def test_la_misma_factura_no_entra_dos_veces(self):
        self.confirmar(self.hacer('cargar_factura', **self.FACTURA))
        r = self.hacer('cargar_factura', **self.FACTURA)
        self.assertIn('ya está cargado', ' '.join(r['avisos']))
        with self.assertRaisesMessage(ErrorPedido, 'ya está cargado'):
            self.confirmar(r)
        self.hueco.refresh_from_db()
        self.assertEqual(self.hueco.stock_actual, 4000)

    def test_iva_incluido_y_kilos_a_barras(self):
        r = self.hacer('cargar_factura', proveedor='Aceros Sur', iva_incluido=True, items=[{'nombre': 'hierro 8mm', 'cantidad': 474, 'unidad': 'KG', 'costo': 1210}])
        f = r['borrador'].datos['filas'][0]
        self.assertEqual((D(f['cantidad']), D(f['costo'])), (100, 4740))  # 1210 -> 1000 el kilo; 4,74 kg por barra
        self.confirmar(r)
        self.assertTrue(Proveedor.objects.filter(nombre='Aceros Sur').exists())

    def test_factura_cierra_el_pedido_que_se_esperaba(self):
        pedido = crear_compra(self.proveedor, [{'producto_id': self.hueco.pk, 'cantidad': 1500, 'costo': 440}])
        r = self.hacer('cargar_factura', **{**self.FACTURA, 'items': self.FACTURA['items'][:1]})
        self.assertEqual(r['borrador'].datos['campos']['pedido'], pedido.pk)
        self.confirmar(r)
        pedido.refresh_from_db()
        self.assertEqual((Compra.objects.count(), pedido.estado, pedido.comprobante), (1, Compra.PARCIAL, 'A-0003-00012345'))

    def test_factura_ilegible(self):
        with self.assertRaisesMessage(ErrorPedido, 'No pude leer los renglones'):
            self.hacer('cargar_factura', proveedor='x', items=[])

    def test_pedir_y_recibir(self):
        r = self.hacer('pedir_a_proveedor', proveedor='ladrillera', items=[{'nombre': 'hueco del 12', 'cantidad': 2000}, {'nombre': 'hueco del 8', 'cantidad': 500}])
        r = self.confirmar(r)
        compra = Compra.objects.get()
        self.assertEqual((compra.estado, compra.total), (Compra.PEDIDA, 2000 * 410 + 500 * 310))
        self.hueco.refresh_from_db()
        self.assertEqual(self.hueco.stock_actual, 3000)
        boton = r['botones'][0]
        r = ejecutar(self.usuario, boton['accion'], {**boton['parametros'], 'items': [{'nombre': 'hueco del 8', 'cantidad': 0}, {'nombre': 'hueco del 12', 'cantidad': 1900}]})
        self.confirmar(r)
        compra.refresh_from_db()
        self.hueco.refresh_from_db()
        self.assertEqual((compra.estado, self.hueco.stock_actual), (Compra.PARCIAL, 4900))

    def test_recepcion_vieja_no_suma_dos_veces(self):
        from compras.servicios import recibir
        compra = crear_compra(self.proveedor, [{'producto_id': self.hueco.pk, 'cantidad': 100}])
        r = self.hacer('recibir_pedido', proveedor='ladrillera')
        recibir(compra, [{'producto_id': self.hueco.pk, 'cantidad': 50}])  # alguien la cargó por la pantalla
        with self.assertRaisesMessage(ErrorPedido, 'cambió mientras la mirabas'):
            self.confirmar(r)

    def test_varios_pedidos_pregunta_cual(self):
        for _ in range(2):
            crear_compra(self.proveedor, [{'producto_id': self.hueco.pk, 'cantidad': 1}])
        r = self.hacer('recibir_pedido')
        self.assertEqual(len(r['botones']), 2)
        self.assertEqual(len(self.hacer('ver_compras')['tabla']['filas']), 2)

    def test_reponer_arma_el_pedido(self):
        Producto.objects.filter(pk=self.hueco.pk).update(stock_actual=10, stock_critico=100)
        self.hueco.proveedores.add(self.proveedor)
        r = self.hacer('reponer')
        b = r['botones'][0]
        self.confirmar(ejecutar(self.usuario, b['accion'], b['parametros']))
        self.assertEqual(Compra.objects.get().detalles.get().cantidad, 190)
        self.assertIn('No hay nada urgente', self.hacer('reponer')['respuesta'])  # ya viene en camino


class PreciosYConsultasTests(Base):
    def test_precio_y_stock(self):
        r = self.hacer('buscar_productos', productos=['hueco 12x18x33'])
        self.assertIn('$ 992,20 con IVA. Hay 3.000 un.', r['respuesta'])
        r = self.hacer('buscar_productos', productos=['hueco del 12', 'zapallo'])
        self.assertIn('zapallo', r['avisos'][0])

    def test_subir_y_deshacer(self):
        r = self.hacer('cambiar_precios', porcentaje=10, productos=['cemento'])
        self.assertEqual(len(r['borrador'].datos['cambios']), 2)  # los cementos, no el porcelanato símil cemento
        hecho = self.confirmar(r)
        self.cemento.refresh_from_db()
        self.assertEqual(self.cemento.precio, 10780)
        otro = self.p['Cemento de albañilería 40 kg']
        Producto.objects.filter(pk=otro.pk).update(precio=9999)  # alguien lo tocó después
        b = hecho['botones'][0]
        ejecutar(self.usuario, b['accion'], b['parametros'])
        self.cemento.refresh_from_db()
        otro.refresh_from_db()
        self.assertEqual((self.cemento.precio, otro.precio), (9800, 9999))
        with self.assertRaises(ErrorPedido):
            ejecutar(self.usuario, b['accion'], b['parametros'])

    def test_no_pisa_un_cambio_ajeno(self):
        r = self.hacer('cambiar_precios', porcentaje=10, productos=['caño'])
        Producto.objects.filter(nombre__startswith='Caño').update(precio=1)
        self.assertIn('0 productos', self.confirmar(r)['respuesta'])

    def test_filtros_y_limites(self):
        Producto.objects.filter(pk=self.hueco.pk).update(categoria=Categoria.objects.create(nombre='Mampostería'))
        self.assertEqual(len(self.hacer('cambiar_precios', porcentaje='-5', categoria='mamposteria')['borrador'].datos['cambios']), 1)
        self.assertEqual(len(self.hacer('cambiar_precios', porcentaje=3, todos=True)['borrador'].datos['cambios']), len(CATALOGO))
        for p in ({'porcentaje': 8}, {'productos': ['cemento']}, {'porcentaje': 5000, 'todos': True}, {'porcentaje': 'x', 'todos': True}, {'porcentaje': 5, 'productos': ['zapallo']}):
            with self.assertRaises(ErrorPedido, msg=p):
                self.hacer('cambiar_precios', **p)

    def test_fijar_precio_con_iva(self):
        self.confirmar(self.hacer('cambiar_precios', valor=12100, con_iva=True, productos=['cemento portland']))
        self.cemento.refresh_from_db()
        self.assertEqual(self.cemento.precio, 10000)
        self.assertEqual(len(self.hacer('cambiar_precios', valor=1, productos=['hueco'])['botones']), 3)  # ¿cuál?

    def test_ventas_deudas_y_cliente(self):
        cliente, medio = Cliente.objects.create(nombre='Ana', apellido='Suárez', cuit='27111'), MedioPago.objects.create(nombre='Efvo')
        self.assertIn('No hay ventas', self.hacer('resumen_ventas')['respuesta'])
        for estado, dias in (('IMPAGA', 0), ('SALDADA', 1)):
            v = Venta.objects.create(cliente=cliente, vendedor=self.usuario, tipo_factura='X', receptor='x', medio_pago=medio, totales=1000, estado_pago=estado)
            Venta.objects.filter(pk=v.pk).update(fecha=timezone.now() - timedelta(days=dias))
        self.assertIn('$ 1.000', self.hacer('resumen_ventas', periodo='hoy')['respuesta'])
        self.assertIn('$ 2.000', self.hacer('resumen_ventas', periodo='7d')['respuesta'])
        self.assertIn('1 cliente debe $ 1.000', self.hacer('ver_deudas')['respuesta'])
        self.assertEqual(len(self.hacer('ver_cliente', cliente='ana suarez')['medidas']), 2)
        self.assertIn('No hay envíos', self.hacer('ver_envios')['respuesta'])

    def test_crear_cliente_pide_el_cuit(self):
        r = self.hacer('crear_cliente', nombre='Ana', cuit='')
        with self.assertRaisesMessage(ErrorPedido, 'CUIT o DNI'):
            self.confirmar(r)
        self.confirmar(r, campos={'nombre': 'Ana', 'cuit': '27111111115', 'condicion_fiscal': 'MT'})
        self.assertEqual(Cliente.objects.get().condicion_fiscal, 'MT')

    def test_todas_las_pantallas_existen(self):
        for destino in DESTINOS:
            self.assertTrue(self.hacer('ir_a', destino=destino)['enlaces'][0]['url'].startswith('/'))


class ApiTests(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.usuario)

    def mandar(self, respuesta=None, archivo=None, **datos):
        with patch('asistente.views.interpretar', side_effect=respuesta if isinstance(respuesta, Exception) else None, return_value=respuesta) as ia:
            if archivo:
                r = self.client.post(reverse('jarvis_mensaje'), {**datos, 'archivo': archivo})
            else:
                r = self.client.post(reverse('jarvis_mensaje'), json.dumps(datos), 'application/json')
        return r, ia

    def test_piden_sesion(self):
        self.client.logout()
        for nombre in ('jarvis_estado', 'jarvis_productos'):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 302)
        for nombre in ('jarvis_mensaje', 'jarvis_confirmar', 'jarvis_descartar', 'jarvis_limpiar'):
            self.assertEqual(self.client.post(reverse(nombre)).status_code, 302)

    def test_charla_completa(self):
        r, ia = self.mandar({'accion': 'armar_presupuesto', 'parametros': {'items': [{'nombre': 'hueco del 12', 'cantidad': 5}]}, 'respuesta': 'ok'}, mensaje='5 huecos del 12')
        contexto = ia.call_args.args[4]
        self.assertEqual((contexto['charla'], contexto['borrador_abierto']), ([], None))
        b = r.json()['mensaje']['borrador']
        self.assertEqual(b['filas'][0]['producto_id'], self.hueco.pk)
        # Lo que tocó en la tarjeta llega a Jarvis con el pedido siguiente.
        cambios = {'id': b['id'], 'filas': [{'n': 1, 'producto_id': self.hueco.pk, 'cantidad': 80}], 'campos': {}}
        _, ia = self.mandar({'accion': 'responder', 'parametros': {}, 'respuesta': 'Dale'}, mensaje='y arena?', borrador=cambios)
        contexto = ia.call_args.args[4]
        self.assertEqual(contexto['borrador_abierto']['items'][0]['cantidad'], 80)
        self.assertEqual([t['quien'] for t in contexto['charla']], ['persona', 'jarvis'])
        estado = self.client.get(reverse('jarvis_estado')).json()
        self.assertEqual([m['propio'] for m in estado['mensajes']], [True, False, True, False])
        self.assertEqual(estado['mensajes'][1]['borrador']['filas'][0]['cantidad'], 80)
        r = self.client.post(reverse('jarvis_confirmar'), json.dumps(cambios), 'application/json')
        self.assertIn('Creé el presupuesto', r.json()['mensaje']['texto'])
        self.assertEqual(self.client.post(reverse('jarvis_confirmar'), json.dumps(cambios), 'application/json').status_code, 400)
        estado = self.client.get(reverse('jarvis_estado')).json()
        self.assertEqual((estado['mensajes'][1]['nota'], 'borrador' in estado['mensajes'][1]), ('Confirmado', False))

    def test_boton_no_gasta_ia(self):
        r, ia = self.mandar(mensaje='¿Qué repongo?', accion='reponer', parametros={})
        ia.assert_not_called()
        self.assertIn('No hay nada urgente', r.json()['mensaje']['texto'])
        self.assertEqual(self.mandar(mensaje='x', accion='borrar_todo')[0].status_code, 400)

    def test_foto(self):
        foto = SimpleUploadedFile('factura.jpg', b'x', 'image/jpeg')
        r, ia = self.mandar({'accion': 'cargar_factura', 'parametros': ComprasTests.FACTURA}, archivo=foto)
        self.assertEqual(ia.call_args.args[3].name, 'factura.jpg')
        self.assertEqual(r.json()['mensaje']['borrador']['tipo'], 'ingreso')
        self.assertIn('factura.jpg', self.client.get(reverse('jarvis_estado')).json()['mensajes'][0]['texto'])
        for malo in (SimpleUploadedFile('a.exe', b'x', 'application/octet-stream'),):
            self.assertEqual(self.mandar(archivo=malo)[0].status_code, 400)

    def test_respuestas_raras_de_la_ia_no_rompen(self):
        raras = [{'accion': 'inventada'}, {'accion': 'armar_presupuesto', 'parametros': 'x'}, {'accion': 'armar_presupuesto', 'parametros': {'items': [None, 3, {'cantidad': []}], 'cliente': {'a': 1}}},
                 {'accion': 'calcular_obra', 'parametros': {'ambientes': 'x', 'elementos': [1], 'materiales': []}}, {'accion': 'calcular_superficie', 'parametros': {'figuras': {'a': 1}}},
                 {'accion': 'cargar_factura', 'parametros': {'items': [{'nombre': 'x', 'cantidad': 'mil', 'costo': 'gratis'}], 'fecha': 'ayer'}}, {'accion': 'cambiar_precios', 'parametros': {'porcentaje': 'NaN', 'todos': True}},
                 {'accion': 'recibir_pedido', 'parametros': {'compra_id': 'abc', 'items': 'x'}}, {'accion': 'resumen_ventas', 'parametros': {'periodo': 5, 'desde': '2026-99-99'}}, {},
                 {'accion': ['x'], 'parametros': None}, {'accion': 'deshacer_precios', 'parametros': {'borrador_id': 'zz'}}]
        for rara in raras:
            with self.assertNoLogs('asistente.views', level='ERROR'):  # se resuelven con un mensaje, no con una excepción
                r, _ = self.mandar(rara, mensaje='hola')
            self.assertEqual(r.status_code, 200, msg=rara)
            self.assertTrue(r.json()['mensaje']['texto'], msg=rara)

    def test_jarvis_caido(self):
        r, _ = self.mandar(JarvisError('Se alcanzó el límite diario de Jarvis.'), mensaje='hola')
        self.assertIn('límite diario', r.json()['mensaje']['texto'])

    def test_un_error_nuestro_no_corta_la_charla(self):
        with patch.dict(ACCIONES, {'responder': ACCIONES['responder'].__class__('responder', lambda *a: 1 / 0)}), self.assertLogs('asistente.views', level='ERROR'):
            r, _ = self.mandar({'accion': 'responder'}, mensaje='hola')
        self.assertIn('No pude resolver', r.json()['mensaje']['texto'])

    def test_cada_persona_ve_lo_suyo(self):
        self.mandar({'accion': 'armar_presupuesto', 'parametros': {'items': [{'nombre': 'hueco del 12', 'cantidad': 5}]}}, mensaje='secreto')
        self.client.force_login(get_user_model().objects.create_superuser('otro', password='x'))
        self.assertEqual(self.client.get(reverse('jarvis_estado')).json()['mensajes'], [])
        self.assertEqual(self.client.post(reverse('jarvis_descartar'), json.dumps({'id': Borrador.objects.get().pk}), 'application/json').status_code, 400)

    def test_descartar_y_charla_nueva(self):
        r, _ = self.mandar({'accion': 'armar_presupuesto', 'parametros': {'items': [{'nombre': 'hueco del 12', 'cantidad': 5}]}}, mensaje='a')
        self.assertTrue(self.client.post(reverse('jarvis_descartar'), json.dumps({'id': r.json()['mensaje']['borrador']['id']}), 'application/json').json()['ok'])
        self.assertEqual(self.client.get(reverse('jarvis_estado')).json()['mensajes'][1]['nota'], 'Borrador descartado')
        self.mandar({'accion': 'armar_presupuesto', 'parametros': {'items': [{'nombre': 'hueco del 12', 'cantidad': 5}]}}, mensaje='b')
        self.client.post(reverse('jarvis_limpiar'))
        self.assertEqual((Mensaje.objects.count(), Borrador.objects.filter(estado='ABIERTO').count()), (0, 0))

    def test_buscar_para_la_tarjeta(self):
        r = self.client.get(reverse('jarvis_productos'), {'q': 'hierro'}).json()['productos']
        self.assertEqual((len(r), r[0]['precio']), (2, 9900))
        self.assertEqual(self.client.get(reverse('jarvis_productos'), {'q': 'hierro', 'compra': 1}).json()['productos'][0]['precio'], 4950)

    def test_el_contexto_no_lleva_precios_ni_clientes(self):
        Cliente.objects.create(nombre='Clienta', apellido='Reservada', cuit='1')
        texto = json.dumps(armar(self.usuario), ensure_ascii=False)
        self.assertNotIn('Reservada', texto)
        self.assertNotIn('9800', texto)
        self.assertLess(len(texto), 40000)  # tope de la habilidad en JarvisService
        self.assertIn('Ladrillera del Oeste S.A.', texto)

    def test_el_chat_aparece_en_las_pantallas(self):
        self.assertContains(self.client.get(reverse('compras')), f'data-endpoint="{reverse("jarvis_mensaje")}"')
