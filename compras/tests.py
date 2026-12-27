import json
from datetime import timedelta
from decimal import Decimal as D

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from productos.models import Producto, Proveedor
from sales.models import DetalleVenta, MedioPago, Venta

from .models import Compra
from .servicios import ErrorCompra, cancelar, compra_repetida, crear_compra, margen_habitual, recibir, sugerir_reposicion, texto_pedido


class ComprasBase(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_superuser('compras', password='x')
        self.proveedor = Proveedor.objects.create(nombre='Ladrillera del Oeste', telefono='011 4555-1234')
        self.ladrillo = Producto.objects.create(nombre='Ladrillo hueco 12x18x33', sku='L12', costo=D('500'), precio=D('800'), stock_actual=100, stock_critico=200)
        self.cal = Producto.objects.create(nombre='Cal hidráulica 25 kg', sku='CAL', costo=D('4000'), precio=D('6000'), stock_actual=50, unidad_medida='BOL')

    def pedir(self, **extra):
        return crear_compra(self.proveedor, [{'producto_id': self.ladrillo.pk, 'cantidad': 1000, 'costo': 0},
                                             {'producto_id': self.cal.pk, 'cantidad': 10, 'costo': '4100'}], self.usuario, **extra)

    def linea(self, producto, cantidad, costo=0):
        return {'producto_id': producto.pk, 'cantidad': cantidad, 'costo': costo}


class ServiciosTests(ComprasBase):
    def test_pedir_no_toca_el_stock(self):
        compra = self.pedir()
        self.ladrillo.refresh_from_db()
        self.assertEqual(self.ladrillo.stock_actual, 100)
        self.assertEqual(compra.estado, Compra.PEDIDA)
        self.assertEqual(compra.total, D('541000'))  # sin costo cargado usa el del producto

    def test_recibir_por_partes(self):
        compra = recibir(self.pedir(), [self.linea(self.ladrillo, 600, 550)])
        self.ladrillo.refresh_from_db()
        self.assertEqual((self.ladrillo.stock_actual, self.ladrillo.costo, self.ladrillo.precio), (700, D('550'), D('800')))
        self.assertEqual(compra.estado, Compra.PARCIAL)
        self.assertIn(self.proveedor, self.ladrillo.proveedores.all())
        compra = recibir(compra, [self.linea(self.ladrillo, 400), self.linea(self.cal, 10)], 'R-1')
        self.assertEqual((compra.estado, compra.comprobante), (Compra.RECIBIDA, 'R-1'))
        self.ladrillo.refresh_from_db()
        self.assertEqual(self.ladrillo.stock_actual, 1100)
        with self.assertRaisesMessage(ErrorCompra, 'ya está recibida'):
            recibir(compra, [self.linea(self.cal, 1)])

    def test_mantener_margen_ajusta_el_precio(self):
        recibir(self.pedir(), [self.linea(self.ladrillo, 1000, 600)], mantener_margen=True)
        self.ladrillo.refresh_from_db()
        self.assertEqual(self.ladrillo.precio, D('960'))

    def test_la_misma_pantalla_no_suma_dos_veces(self):
        compra = self.pedir()
        version = compra.version
        recibir(compra, [self.linea(self.ladrillo, 100)], version=version)
        with self.assertRaisesMessage(ErrorCompra, 'cambió mientras la mirabas'):
            recibir(compra, [self.linea(self.ladrillo, 100)], version=version)
        self.ladrillo.refresh_from_db()
        self.assertEqual(self.ladrillo.stock_actual, 200)

    def test_llega_algo_que_no_estaba_en_el_pedido(self):
        compra = crear_compra(self.proveedor, [self.linea(self.ladrillo, 10)])
        compra = recibir(compra, [self.linea(self.ladrillo, 10), self.linea(self.cal, 5)])
        self.assertEqual((compra.estado, compra.detalles.count()), (Compra.RECIBIDA, 2))

    def test_cantidades_invalidas(self):
        for cantidad in ('abc', -1, 'NaN', 'Infinity', 10 ** 12):
            with self.assertRaises(ErrorCompra):
                crear_compra(self.proveedor, [self.linea(self.ladrillo, cantidad)])
        with self.assertRaisesMessage(ErrorCompra, 'no tiene productos'):
            crear_compra(self.proveedor, [self.linea(self.ladrillo, 0)])

    def test_cancelar(self):
        self.assertEqual(cancelar(self.pedir()).estado, Compra.CANCELADA)
        parcial = recibir(self.pedir(), [self.linea(self.cal, 1)])
        self.assertEqual(cancelar(parcial).estado, Compra.RECIBIDA)  # queda lo que llegó

    def test_comprobante_repetido(self):
        compra = self.pedir(comprobante='A-0001-123')
        self.assertEqual(compra_repetida(self.proveedor, ' a-0001-123 '), compra)
        self.assertIsNone(compra_repetida(Proveedor.objects.create(nombre='Otro'), 'A-0001-123'))
        self.assertIsNone(compra_repetida(self.proveedor, ''))

    def test_cada_entrega_guarda_su_remito(self):
        compra = self.pedir()
        d = compra.detalles.first()
        for numero in ('R-10', 'R-11', 'r-11'):
            compra = recibir(compra, [{'producto_id': d.producto_id, 'cantidad': 1, 'costo': 0}], numero)
        self.assertEqual(compra.comprobantes, ['R-10', 'R-11'])
        self.assertEqual(compra_repetida(self.proveedor, 'R-10'), compra)
        self.assertIsNone(compra_repetida(self.proveedor, 'R-1'))

    def test_margen_habitual(self):
        self.assertEqual(margen_habitual(), D('1.55'))  # mediana de 1,6 y 1,5
        Producto.objects.all().delete()
        self.assertEqual(margen_habitual(), D('1.40'))

    def test_reposicion_usa_ventas_y_descuenta_lo_que_viene(self):
        venta = Venta.objects.create(vendedor=self.usuario, tipo_factura='X', receptor='x', medio_pago=MedioPago.objects.create(nombre='Efvo'), totales=1)
        DetalleVenta.objects.create(venta=venta, producto=self.ladrillo, cantidad=3000, precio_unitario_historico=1)
        vieja = Venta.objects.create(vendedor=self.usuario, tipo_factura='X', receptor='x', medio_pago=venta.medio_pago, totales=1)
        DetalleVenta.objects.create(venta=vieja, producto=self.ladrillo, cantidad=9000, precio_unitario_historico=1)
        Venta.objects.filter(pk=vieja.pk).update(fecha=timezone.now() - timedelta(days=60))
        self.ladrillo.proveedores.add(self.proveedor)
        grupos = sugerir_reposicion()
        self.assertEqual(len(grupos), 1)  # la cal no tiene stock crítico
        self.assertEqual((grupos[0]['proveedor'], grupos[0]['items'][0]['cantidad']), (self.proveedor, 2000))  # 3000/30*21 - 100
        crear_compra(self.proveedor, [self.linea(self.ladrillo, 1500)])
        self.assertEqual(sugerir_reposicion()[0]['items'][0]['cantidad'], 500)
        crear_compra(self.proveedor, [self.linea(self.ladrillo, 500)])
        self.assertEqual(sugerir_reposicion(), [])

    def test_texto_para_el_proveedor_no_muestra_costos(self):
        texto = texto_pedido(self.pedir(), 'Corralón Norte')
        self.assertIn('- 1000 un. · Ladrillo hueco 12x18x33 (L12)', texto)
        self.assertNotIn('$', texto)


class PantallasTests(ComprasBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.usuario)

    def test_piden_sesion(self):
        self.client.logout()
        for nombre in ('compras', 'compra_nueva', 'compras_reponer', 'compras_buscar_productos'):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 302)

    def test_crear_ver_y_recibir(self):
        r = self.client.post(reverse('compra_nueva'), json.dumps({
            'proveedor_id': self.proveedor.pk, 'lineas': [self.linea(self.ladrillo, 100, 510)], 'notas': 'Con descarga'}), 'application/json')
        compra = Compra.objects.get()
        self.assertEqual(r.json()['url'], reverse('compra_detalle', args=[compra.pk]))
        html = self.client.get(r.json()['url']).content.decode()
        self.assertIn('wa.me/5491145551234', html)
        d = compra.detalles.get()
        datos = {'version': '', f'cantidad_{d.pk}': '100', f'costo_{d.pk}': '510', 'comprobante': 'R-9'}
        for _ in range(2):  # doble envío del formulario
            self.client.post(reverse('compra_recibir', args=[compra.pk]), datos)
        self.ladrillo.refresh_from_db()
        self.assertEqual(self.ladrillo.stock_actual, 200)
        self.assertContains(self.client.get(r.json()['url']), 'R-9')

    def test_errores_al_crear(self):
        for datos, texto in (({}, 'Agregá al menos un producto'), ({'lineas': []}, 'Elegí el proveedor'),
                             ({'lineas': [], 'proveedor_id': self.proveedor.pk}, 'no tiene productos')):
            r = self.client.post(reverse('compra_nueva'), json.dumps(datos), 'application/json')
            self.assertEqual(r.status_code, 400)
            self.assertIn(texto, r.json()['error'])
        self.assertEqual(self.client.post(reverse('compra_nueva'), '[1]', 'application/json').status_code, 400)

    def test_lista_filtra_y_busca(self):
        self.pedir(comprobante='F-77')
        cancelar(self.pedir())
        self.assertContains(self.client.get(reverse('compras')), 'Ladrillera del Oeste', count=2)
        self.assertContains(self.client.get(reverse('compras'), {'estado': 'CANCELADA'}), 'Ladrillera del Oeste', count=1)
        self.assertContains(self.client.get(reverse('compras'), {'q': 'f-77'}), 'Ladrillera del Oeste', count=1)
        self.assertContains(self.client.get(reverse('compras'), {'q': 'zzz'}), 'No hay compras con esas condiciones')

    def test_reposicion_y_pedido_precargado(self):
        self.ladrillo.proveedores.add(self.proveedor)
        self.assertContains(self.client.get(reverse('compras_reponer')), 'Ladrillo hueco 12x18x33')
        r = self.client.get(reverse('compra_nueva'), {'reponer': 1, 'proveedor': self.proveedor.pk})
        self.assertEqual(r.context['lineas'][0]['cantidad'], 300)  # el doble del crítico menos lo que queda

    def test_cancelar(self):
        compra = self.pedir()
        self.client.post(reverse('compra_cancelar', args=[compra.pk]))
        compra.refresh_from_db()
        self.assertEqual(compra.estado, Compra.CANCELADA)
