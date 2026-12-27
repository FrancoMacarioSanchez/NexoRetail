from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase
from django.urls import reverse

from productos.models import Categoria, Producto
from sales.models import Cliente, DetalleVenta, MedioPago, Presupuesto, Venta

from .views import SECCIONES, periodo_anterior, rango_desde_request


class RangoTest(TestCase):

    def rango(self, **params):
        return rango_desde_request(RequestFactory().get('/', params), hoy=date(2026, 11, 30))

    def test_periodos(self):
        self.assertEqual(self.rango(p='hoy')[:2], (date(2026, 11, 30), date(2026, 11, 30)))
        self.assertEqual(self.rango(p='mes')[:2], (date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(self.rango(p='mes_anterior')[:2], (date(2026, 10, 1), date(2026, 10, 31)))
        self.assertEqual(self.rango()[:2], (date(2026, 11, 1), date(2026, 11, 30)))  # 30 días por defecto

    def test_personalizado_invertido(self):
        self.assertEqual(self.rango(p='custom', desde='2026-11-10', hasta='2026-11-01')[:2],
                         (date(2026, 11, 1), date(2026, 11, 10)))

    def test_periodo_anterior(self):
        self.assertEqual(periodo_anterior(date(2026, 11, 1), date(2026, 11, 30)),
                         (date(2026, 10, 2), date(2026, 10, 31)))


class InformesVistaTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser('jefe', password='x')
        self.client.force_login(self.user)
        cat = Categoria.objects.create(nombre='Albañilería')
        self.prod = Producto.objects.create(nombre='Cemento', precio=100, costo=60, categoria=cat,
                                            stock_actual=2, stock_critico=5)
        medio = MedioPago.objects.create(nombre='Efectivo')
        cli = Cliente.objects.create(nombre='Juan', cuit='20111111112')
        v = Venta.objects.create(vendedor=self.user, cliente=cli, tipo_factura='B', receptor='Juan',
                                 medio_pago=medio, totales=Decimal('1210'), ganancia_total=Decimal('400'),
                                 estado_pago='IMPAGA', iva_total_discriminado={'21.0': 210})
        DetalleVenta.objects.create(venta=v, producto=self.prod, cantidad=10, precio_unitario_historico=100)
        Presupuesto.objects.create(cliente=cli, presupuestante=self.user, total=500)

    def test_todas_las_secciones_cargan(self):
        for clave, _ in SECCIONES:
            r = self.client.get(reverse('informes'), {'s': clave, 'p': 'mes'})
            self.assertEqual(r.status_code, 200, clave)

    def test_resumen_calcula_kpis(self):
        r = self.client.get(reverse('informes'), {'s': 'resumen', 'p': 'hoy'})
        d = r.context['d']
        self.assertEqual(d['k']['total'], Decimal('1210'))
        self.assertEqual(d['k']['iva'], Decimal('210'))
        self.assertEqual(d['impagas_total'], Decimal('1210'))
        self.assertEqual(d['stock_critico'], 1)

    def test_productos_ganancia_estimada(self):
        r = self.client.get(reverse('informes'), {'s': 'productos', 'p': 'hoy'})
        fila = r.context['d']['filas'][0]
        self.assertEqual(fila['facturado'], Decimal('1000'))
        self.assertEqual(fila['ganancia'], Decimal('400'))

    def test_htmx_devuelve_parcial(self):
        r = self.client.get(reverse('informes'), {'s': 'ventas'}, HTTP_HX_REQUEST='true')
        self.assertTemplateUsed(r, 'informes/_cuerpo.html')
        self.assertTemplateNotUsed(r, 'informes/index.html')

    def test_exportar_csv(self):
        for tabla in ('ventas', 'productos', 'clientes', 'inventario', 'presupuestos', 'obra'):
            r = self.client.get(reverse('informes'), {'export': tabla, 'p': 'mes'})
            self.assertEqual(r['Content-Type'], 'text/csv; charset=utf-8', tabla)
        r = self.client.get(reverse('informes'), {'export': 'ventas', 'p': 'mes'})
        self.assertIn('Juan', r.content.decode('utf-8'))

    def test_requiere_login(self):
        self.client.logout()
        r = self.client.get(reverse('informes'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login/', r['Location'])
