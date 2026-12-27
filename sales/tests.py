from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model

from productos.models import Producto
from .models import DetalleVenta, MedioPago, Venta


class ComprobanteSinCostos(TestCase):
    def test_el_neto_sale_de_los_precios_y_no_del_costo(self):
        usuario = get_user_model().objects.create_superuser('duenio', 'd@x.com', 'x')
        producto = Producto.objects.create(nombre='Cemento', costo=4321, precio=8000)
        venta = Venta.objects.create(vendedor=usuario, receptor='Mostrador', tipo_factura='X', costo_total=8642, totales=19360,
                                     medio_pago=MedioPago.objects.create(nombre='Efectivo', permite_comprobante_interno=True))
        DetalleVenta.objects.create(venta=venta, producto=producto, cantidad=2, precio_unitario_historico=8000)
        self.assertEqual(venta.neto_gravado, 16000)
        from django.template.loader import render_to_string
        html = render_to_string('pdf_remito.html', {'venta': venta, 'detalles': venta.detalles.all()})
        self.assertNotIn('8642', html.replace('.', ''))
        self.client.force_login(usuario)
        self.assertEqual(self.client.get(reverse('descargar_remito_pdf', args=[venta.pk])).status_code, 200)
