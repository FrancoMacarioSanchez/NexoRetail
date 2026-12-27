"""Factura electrónica, notas de crédito y anulación. APIServiceARCA está simulado: no sale nada a ARCA."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import TestCase, modify_settings, override_settings
from django.urls import reverse

from core.models import Empleado
from productos.models import Producto

from . import arca
from .comprobante import armar_pdf
from .models import Cliente, DetalleVenta, Envio, MedioPago, Presupuesto, Venta
from .servicios import NoSePuedeAnular, anular_venta, reemplazar_detalles

EMPRESA = SimpleNamespace(nombre='Corralón Sur', cuit='30-70707070-7', condicion_fiscal='RI', punto_venta='0004', direccion='Ruta 3',
                          telefono='', delegacion_aprobada=True, api_key_arca='', ingresos_brutos='', inicio_actividades=date(2020, 1, 2),
                          texto_comprobantes='Entrega en 48 h.', get_condicion_fiscal_display=lambda: 'Responsable Inscripto')


class ConEmpresa:
    """Middleware de prueba: pone una empresa con la facturación lista."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.tenant = EMPRESA
        return self.get_response(request)


def respuesta(codigo=201, **datos):
    r = mock.Mock(status_code=codigo)
    r.json.return_value = {'status': 'ok', 'cae': '75123456789012', 'numero': 15, 'vencimiento_cae': '20270106',
                           'fecha_comprobante': '20261227', **datos} if codigo in (200, 201) else datos
    return r


@override_settings(ARCA_API_KEY='clave', ARCA_API_URL='https://arca.test/emitir/')
@modify_settings(MIDDLEWARE={'append': 'sales.test_arca.ConEmpresa'})
class ArcaTests(TestCase):
    def setUp(self):
        self.duenio = get_user_model().objects.create_superuser('duenio', 'd@x.com', 'x')
        self.efectivo = MedioPago.objects.create(nombre='Efectivo')
        self.cemento = Producto.objects.create(sku='C1', nombre='Cemento', costo=5000, precio=Decimal('8000.10'), alicuota=21, stock_actual=10)
        self.hierro = Producto.objects.create(sku='H1', nombre='Hierro', costo=100, precio=Decimal('333.33'), alicuota=Decimal('10.5'), stock_actual=50)
        self.ri = Cliente.objects.create(nombre='Obras SRL', condicion_fiscal='RI', cuit='30-71234567-1')
        self.cf = Cliente.objects.create(nombre='Ana', condicion_fiscal='CF', cuit='28123456')
        self.client.force_login(self.duenio)

    def presupuesto(self, cliente):
        p = Presupuesto.objects.create(cliente=cliente, presupuestante=self.duenio)
        return reemplazar_detalles(p, [(self.cemento, Decimal('2')), (self.hierro, Decimal('3'))])

    def vender(self, cliente, letra, **extra):
        p = self.presupuesto(cliente)
        r = self.client.post(reverse('presupuesto_convertir', args=[p.pk]), {
            'tipo_factura': letra, 'medio_pago': self.efectivo.pk, 'estado_pago': 'SALDADA', **extra})
        self.mensajes = ' '.join(str(m) for m in get_messages(r.wsgi_request))
        return Venta.objects.filter(presupuesto=p).first()

    @mock.patch('sales.arca.requests.post')
    def test_factura_a_cumple_el_contrato_de_apiservicearca(self, post):
        post.return_value = respuesta()
        v = self.vender(self.ri, 'A', requiere_envio='on', costo_envio='1210', direccion_entrega='Obra')
        pedido, headers = post.call_args.kwargs['json'], post.call_args.kwargs['headers']
        self.assertEqual(headers['X-Api-Key'], 'clave')
        self.assertEqual((pedido['tipo_comprobante'], pedido['punto_venta'], pedido['cuit_emisor']), (1, 4, '30707070707'))
        self.assertEqual((pedido['cliente_doc_tipo'], pedido['cliente_doc_nro'], pedido['cliente_condicion_iva']), (80, 30712345671, 1))
        self.assertEqual(pedido['referencia'], f'venta-{v.pk}')
        self.assertEqual({i['id'] for i in pedido['iva']}, {4, 5})
        self.assertEqual(sum(Decimal(i['base']) + Decimal(i['importe']) for i in pedido['iva']), Decimal(pedido['monto_total']))
        self.assertEqual(Decimal(pedido['monto_total']), v.totales)
        self.assertEqual((v.cae, v.numero_comprobante, v.numero, v.fecha_vencimiento_cae), ('75123456789012', 15, '0004-00000015', date(2027, 1, 6)))
        self.assertFalse(v.arca_incierto)
        self.assertTrue(armar_pdf(v, EMPRESA).read().startswith(b'%PDF'))

    @mock.patch('sales.arca.requests.post')
    def test_la_letra_tiene_que_corresponder_y_si_no_no_se_vende(self, post):
        self.assertIsNone(self.vender(self.cf, 'A'))
        self.assertIn('Factura B', self.mensajes)
        post.assert_not_called()
        self.cemento.refresh_from_db()
        self.assertEqual(self.cemento.stock_actual, 10)
        monotributo = SimpleNamespace(**{**vars(EMPRESA), 'condicion_fiscal': 'MT'})
        self.assertEqual(arca.letras_posibles(monotributo, self.ri), ['C'])
        for campo, valor in (('cuit', ''), ('condicion_fiscal', 'CF'), ('punto_venta', None), ('delegacion_aprobada', False)):
            self.assertTrue(arca.problema_para_facturar(SimpleNamespace(**{**vars(EMPRESA), campo: valor}), self.ri, 'A'), campo)

    @mock.patch('sales.arca.requests.post')
    def test_si_arca_no_responde_la_venta_queda_y_se_reintenta_con_la_misma_referencia(self, post):
        post.side_effect = requests.ReadTimeout()
        v = self.vender(self.cf, 'B')
        self.assertIsNone(v.cae)
        self.assertTrue(v.arca_incierto)
        with self.assertRaises(NoSePuedeAnular):
            anular_venta(v.pk, self.duenio, 'x', EMPRESA)
        primera = post.call_args.kwargs['json']['referencia']
        self.assertContains(self.client.get(reverse('venta_detalle', args=[v.pk])), 'Pedir factura a ARCA')
        post.side_effect, post.return_value = None, respuesta(200)
        self.client.post(reverse('venta_pedir_cae', args=[v.pk]))
        self.assertEqual(post.call_args.kwargs['json']['referencia'], primera)
        v.refresh_from_db()
        self.assertEqual((v.cae, v.arca_incierto, v.error_arca), ('75123456789012', False, ''))
        post.reset_mock()
        self.client.post(reverse('venta_pedir_cae', args=[v.pk]))
        post.assert_not_called()

    @mock.patch('sales.arca.requests.post')
    def test_rechazo_de_arca_muestra_el_motivo(self, post):
        post.return_value = respuesta(400, status='error', detalle={'errores': [{'mensaje': 'CUIT no habilitado'}]})
        v = self.vender(self.cf, 'B')
        self.assertIn('CUIT no habilitado', v.error_arca)
        self.assertFalse(v.arca_incierto)

    @mock.patch('sales.arca.requests.post')
    def test_anular_con_cae_emite_nota_devuelve_stock_y_libera_el_presupuesto(self, post):
        post.return_value = respuesta()
        v = self.vender(self.ri, 'A', requiere_envio='on', costo_envio='100', direccion_entrega='Obra')
        presupuesto = v.presupuesto
        post.return_value = respuesta(400, status='error', detalle={'errores': ['no']})
        self.client.post(reverse('venta_anular', args=[v.pk]), {'motivo': 'Se arrepintió'})
        v.refresh_from_db()
        self.assertIsNone(v.anulada_el)      # sin nota de crédito no se anula nada
        post.return_value = respuesta(numero=3, cae='76000000000001')
        self.client.post(reverse('venta_anular', args=[v.pk]), {'motivo': 'Se arrepintió'})
        v.refresh_from_db()
        pedido = post.call_args.kwargs['json']
        self.assertEqual((pedido['tipo_comprobante'], pedido['referencia']), (3, f'nc-venta-{v.pk}'))
        self.assertEqual(pedido['asociado'], {'tipo': 1, 'punto_venta': 4, 'numero': 15, 'fecha': '2026-12-27'})
        self.assertEqual((v.nc_numero, v.nc_cae, v.anulada_por), (3, '76000000000001', self.duenio))
        self.cemento.refresh_from_db()
        self.assertEqual(self.cemento.stock_actual, 10)
        self.assertEqual(v.envio.estado, 'X')
        self.assertFalse(Venta.vigentes.exists())
        self.assertFalse(Venta.objects.filter(presupuesto=presupuesto).exists())
        self.assertEqual(self.client.get(reverse('descargar_remito_pdf', args=[v.pk]) + '?nota=1').status_code, 200)
        # Dos veces no devuelve el stock dos veces
        self.client.post(reverse('venta_anular', args=[v.pk]), {'motivo': 'otra vez'})
        self.cemento.refresh_from_db()
        self.assertEqual(self.cemento.stock_actual, 10)

    def test_solo_gerencia_anula_y_hace_falta_un_motivo(self):
        v = self.vender(self.cf, 'X')
        self.client.post(reverse('venta_anular', args=[v.pk]), {'motivo': ' '})
        vendedor = get_user_model().objects.create_user('vende', password='x')
        Empleado.objects.create(usuario=vendedor, rol='VENDEDOR')
        self.client.force_login(vendedor)
        self.assertEqual(self.client.post(reverse('venta_anular', args=[v.pk]), {'motivo': 'x'}).status_code, 403)
        self.assertNotContains(self.client.get(reverse('venta_detalle', args=[v.pk])), 'Anular esta venta')
        v.refresh_from_db()
        self.assertIsNone(v.anulada_el)
        self.assertEqual(anular_venta(v.pk, self.duenio, 'error', EMPRESA).nc_cae, '')

    def test_el_comprobante_lleva_los_datos_de_la_empresa(self):
        v = self.vender(self.cf, 'X')
        html = self.client.get(reverse('venta_detalle', args=[v.pk])).content.decode()
        self.assertIn('Corralón Sur', html)
        self.assertNotIn('30-12345678-9', html)
