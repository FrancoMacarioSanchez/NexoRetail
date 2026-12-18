from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase

from construccion.views import _ip


class SeguridadProduccionTest(TestCase):
    """Lo mínimo para salir a producción: nada interno queda abierto sin login."""

    def test_api_de_empleados_pide_login(self):
        r = self.client.get('/api/recursos-humanos/empleados/')
        self.assertIn(r.status_code, (401, 403))

    def test_api_de_empleados_con_login(self):
        u = User.objects.create_user('vendedor', password='Corralon.2026')
        self.client.force_login(u)
        self.assertEqual(self.client.get('/api/recursos-humanos/empleados/').status_code, 200)

    def test_apis_internas_piden_login(self):
        for url in ('/api/inventario/', '/api/comercial/', '/', '/inventario/', '/ventas/', '/informes/'):
            r = self.client.get(url)
            self.assertIn(r.status_code, (302, 401, 403), url)

    def test_healthz_sin_login(self):
        r = self.client.get('/healthz/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'ok': True})


class IpRealTest(TestCase):
    def test_x_real_ip_manda(self):
        req = RequestFactory().get('/', HTTP_X_REAL_IP='1.2.3.4', HTTP_X_FORWARDED_FOR='9.9.9.9, 1.2.3.4')
        self.assertEqual(_ip(req), '1.2.3.4')

    def test_no_se_puede_falsear_con_forwarded_for(self):
        # El cliente manda "9.9.9.9" y Nginx agrega la IP real al final
        req = RequestFactory().get('/', HTTP_X_FORWARDED_FOR='9.9.9.9, 5.6.7.8')
        self.assertEqual(_ip(req), '5.6.7.8')

    def test_sin_proxy(self):
        self.assertEqual(_ip(RequestFactory().get('/', REMOTE_ADDR='7.7.7.7')), '7.7.7.7')
