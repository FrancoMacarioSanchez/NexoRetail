"""Integración con el Hub de CoreX (customers/corex.py). Corre sin django-tenants."""
import sys
from contextlib import nullcontext
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.test import TestCase, override_settings
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from customers import corex


class DominioTests(TestCase):
    def test_formato_rtl(self):
        self.assertEqual(corex.dominio_para('rtlcorralonsur'), 'rtlcorralonsur.corexit.tech')
        self.assertEqual(corex.dominio_para('corralon_sur'), 'rtlcorralon-sur.corexit.tech')


class RecolectorTests(TestCase):
    def test_metricas_del_dia(self):
        from construccion.models import SolicitudObra
        from productos.models import Producto
        from sales.models import Cliente, MedioPago, Presupuesto, Venta

        get_user_model().objects.create_user('caja', password='x')
        Producto.objects.create(nombre='Ladrillo', precio=10, rol_construccion='LADRILLO')
        Producto.objects.create(nombre='Tornillo', precio=1)
        cli = Cliente.objects.create(nombre='Ana', cuit='20111111112')
        mp, _ = MedioPago.objects.get_or_create(nombre='Efectivo')
        Venta.objects.create(cliente=cli, tipo_factura='B', receptor='Ana', medio_pago=mp, totales=Decimal('1500.50'), cae='123')
        Venta.objects.create(cliente=cli, tipo_factura='X', receptor='Ana', medio_pago=mp, totales=Decimal('500'))
        Presupuesto.objects.create(cliente=cli, total=Decimal('9000'))
        SolicitudObra.objects.create(nombre='Leo', telefono='1', proyecto={})

        m = corex.recolectar(date.today())
        self.assertEqual(m['ventas_cantidad'], 2)
        self.assertAlmostEqual(m['ventas_monto'], 2000.5)
        self.assertEqual(m['comprobantes_arca'], 1)
        self.assertEqual(m['presupuestos'], 1)
        self.assertEqual(m['solicitudes_web'], 1)
        self.assertEqual(m['productos'], 2)
        self.assertEqual(m['productos_obra'], 1)
        self.assertEqual(m['clientes'], 1)
        self.assertEqual(m['usuarios'], 1)
        # Otro día: los contadores en cero, los niveles se mantienen
        ayer = corex.recolectar(date(2020, 1, 1))
        self.assertEqual(ayer['ventas_cantidad'], 0)
        self.assertEqual(ayer['productos'], 2)


class AdminYEstadoTests(TestCase):
    def _admin(self, **settings):
        tenant = SimpleNamespace(schema_name='rtlsur', nombre='Corralón Sur')
        dominios = mock.MagicMock()
        dominios.filter.return_value.values_list.return_value.first.return_value = 'rtlsur.corexit.tech'
        falso = SimpleNamespace(Domain=SimpleNamespace(objects=dominios))
        with mock.patch.object(corex, 'schema_context', lambda s: nullcontext()), \
                mock.patch.dict(sys.modules, {'customers.models': falso}), override_settings(**settings):
            return corex.crear_admin(tenant, {'username': 'franco', 'email': 'f@x.com', 'nombre': 'Franco'})

    def test_admin_sin_password_con_link(self):
        extra = self._admin(EMAIL_HOST='')
        u = get_user_model().objects.get(username='franco')
        self.assertTrue(u.is_superuser)
        self.assertFalse(u.has_usable_password())
        self.assertTrue(extra['link_invitacion'].startswith('https://rtlsur.corexit.tech/cuenta/definir/'))
        self.assertNotIn('invitacion_enviada', extra)
        self.assertIn('EMAIL_HOST', extra['advertencias'][0])

    def test_manda_mail_si_hay_smtp(self):
        from django.core import mail
        extra = self._admin(EMAIL_HOST='smtp.x', EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
        self.assertTrue(extra['invitacion_enviada'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/cuenta/definir/', mail.outbox[0].body)

    def test_suspension_bloquea_al_corralon(self):
        t = SimpleNamespace(activo=True, save=mock.Mock())
        corex.al_cambiar_estado(t, 'suspendido', 'falta de pago')
        self.assertFalse(t.activo)
        corex.al_cambiar_estado(t, 'activo')
        self.assertTrue(t.activo)
        self.assertEqual(t.save.call_count, 2)


class DefinirPasswordTests(TestCase):
    def test_link_de_invitacion(self):
        u = get_user_model().objects.create(username='franco')
        u.set_unusable_password()
        u.save()
        url = f'/cuenta/definir/{urlsafe_base64_encode(force_bytes(u.pk))}/{default_token_generator.make_token(u)}/'
        r = self.client.get(url, follow=True)
        self.assertContains(r, 'Elegí una contraseña')
        r = self.client.post(r.redirect_chain[-1][0], {'new_password1': 'Corralon.2026', 'new_password2': 'Corralon.2026'})
        self.assertRedirects(r, '/login/?definida=1', fetch_redirect_response=False)
        u.refresh_from_db()
        self.assertTrue(u.check_password('Corralon.2026'))
        self.assertContains(self.client.get('/login/?definida=1'), 'Tu contraseña quedó guardada')
        # El link es de un solo uso
        self.assertContains(self.client.get(url, follow=True), 'ya no es válido')
