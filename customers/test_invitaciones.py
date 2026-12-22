"""Invitaciones al dueño del corralón por la API del Hub, de punta a punta."""
import json
import re
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.db import connection
from django.test import TestCase, override_settings

from core.correo_config import configuracion
from customers.models import Client, Domain

TOKEN = 'token-de-prueba'


@override_settings(COREX_AGENT_TOKEN=TOKEN, EMAIL_HOST='smtp.x', ALLOWED_HOSTS=['*'])
class InvitacionesTests(TestCase):
    def setUp(self):
        self.corralon = connection.tenant
        User = get_user_model()
        self.duenio = User.objects.create_superuser('duenio', 'duenio@x.com', 'Vieja.2026', first_name='Ana')
        User.objects.create_user('caja', 'caja@x.com', 'Caja.2026')
        connection.set_schema_to_public()
        publico, _ = Client.objects.get_or_create(schema_name='public', defaults={'nombre': 'Público'})
        Domain.objects.get_or_create(domain='rtlapi.test', defaults={'tenant': publico, 'is_primary': True})
        self.addCleanup(connection.set_tenant, self.corralon)

    def _post(self, accion, datos=None, schema='test', token=TOKEN):
        r = self.client.post(f'/corex/v1/tenants/{schema}/{accion}/', json.dumps(datos or {}),
                             content_type='application/json', headers={'host': 'rtlapi.test', 'authorization': f'Bearer {token}'})
        connection.set_tenant(self.corralon)
        return r

    def _definir(self, link, clave='Nueva.Clave.2026'):
        ruta = re.sub(r'^https://testserver', '', link)
        r = self.client.get(ruta, follow=True)
        self.assertContains(r, 'Elegí una contraseña')
        self.client.post(r.redirect_chain[-1][0], {'new_password1': clave, 'new_password2': clave})
        self.assertTrue(self.client.login(username='duenio', password=clave))
        self.client.logout()
        self.assertContains(self.client.get(ruta, follow=True), 'ya no es válido')

    def test_reenviar_manda_el_mail_y_el_link_sirve_una_vez(self):
        r = self._post('reenviar-invitacion')
        self.assertEqual(r.json(), {'ok': True, 'enviado': True, 'usuario': 'duenio'})
        self.assertEqual(mail.outbox[0].to, ['duenio@x.com'])
        self.duenio.refresh_from_db()
        self.assertTrue(self.duenio.check_password('Vieja.2026'))  # reenviar no toca la clave actual
        self._definir(re.search(r'https://\S+/cuenta/definir/\S+', mail.outbox[0].body)[0])

    def test_blanquear_invalida_la_clave_y_manda_el_mail(self):
        self.assertTrue(self._post('blanquear-usuario').json()['enviado'])
        self.duenio.refresh_from_db()
        self.assertFalse(self.duenio.has_usable_password())
        self._definir(re.search(r'https://\S+/cuenta/definir/\S+', mail.outbox[0].body)[0])

    def test_a_un_usuario_puntual(self):
        self.assertEqual(self._post('reenviar-invitacion', {'username': 'caja'}).json()['usuario'], 'caja')
        self.assertEqual(mail.outbox[0].to, ['caja@x.com'])

    def test_sin_smtp_vuelve_el_link_y_el_motivo(self):
        with override_settings(EMAIL_HOST=''):
            r = self._post('reenviar-invitacion').json()
        self.assertFalse(r['enviado'])
        self.assertIn('EMAIL_HOST', r['detalle'])
        self._definir(r['link'])

    def test_si_falla_el_smtp_vuelve_el_link(self):
        with mock.patch('customers.corex.send_mail', side_effect=OSError('sin conexión')):
            r = self._post('reenviar-invitacion').json()
        self.assertFalse(r['enviado'])
        self.assertIn('sin conexión', r['detalle'])
        self.assertIn('/cuenta/definir/', r['link'])

    def test_errores(self):
        self.assertEqual(self._post('reenviar-invitacion', token='otro').status_code, 401)
        self.assertEqual(self._post('reenviar-invitacion', schema='noexiste').status_code, 404)
        self.assertEqual(self._post('blanquear-usuario', {'username': 'nadie'}).status_code, 404)
        self.assertEqual(mail.outbox, [])


class ConfiguracionCorreoTests(TestCase):
    def _conf(self, **env):
        def booleano(nombre, defecto=False):
            return env[nombre] == 'True' if nombre in env else defecto
        return configuracion(env.get, booleano, 'Nexo Retail', 'no-responder@corexit.tech', 'core.correo_saliente')

    def test_puerto_465_usa_ssl(self):
        c = self._conf(EMAIL_HOST='mail.x', EMAIL_PORT='465')
        self.assertTrue(c['EMAIL_USE_SSL'])
        self.assertFalse(c['EMAIL_USE_TLS'])

    def test_remitente_es_la_casilla(self):
        c = self._conf(EMAIL_HOST='mail.x', EMAIL_HOST_USER='hola@corexit.tech')
        self.assertEqual(c['DEFAULT_FROM_EMAIL'], 'Nexo Retail <hola@corexit.tech>')
