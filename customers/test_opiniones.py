"""Opiniones de los usuarios → Hub (corex_opiniones.py): quién opina y dónde aparece el panel."""
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from core.models import Empleado

PREGUNTA = {'pregunta': {'clave': 'general', 'texto': '¿Qué tal?', 'app': 'X'}}


class OpinionesTests(TestCase):
    def setUp(self):
        u = User.objects.create_user('jefa', password='Clave-larga-934')
        Empleado.objects.update_or_create(usuario=u, defaults={'rol': 'ADMIN'})
        self.client.force_login(u)
        self.c = self.client
        self.quien = {'usuario_id': str(u.pk), 'usuario': 'jefa', 'rol': 'ADMIN', 'tenant': 'test', 'tenant_nombre': 'Corralón de prueba'}

    def test_pregunta_y_guarda_con_su_identidad(self):
        with mock.patch('corex_opiniones._hub', return_value=(200, PREGUNTA)) as hub:
            self.assertEqual(self.c.get('/opiniones/?minutos=40').json(), PREGUNTA)
            r = self.c.post('/opiniones/', {'puntaje': 4, 'comentario': 'Bien', 'referencia': 'r1', 'usuario': 'otro', 'tenant': 'ajeno'},
                            content_type='application/json')
        self.assertEqual(r.status_code, 201)
        for llamada in hub.call_args_list:
            datos = llamada.args[1]
            self.assertEqual({k: datos.get(k) for k in self.quien}, self.quien)
            self.assertTrue(datos['desde'])
        self.assertEqual((datos['puntaje'], datos['comentario'], datos['referencia']), (4, 'Bien', 'r1'))

    def nadie(self, cliente):
        with mock.patch('corex_opiniones._hub') as hub:
            self.assertEqual(cliente.get('/opiniones/?minutos=40').json(), {'pregunta': None})
        hub.assert_not_called()

    def test_el_demo_y_los_anonimos_no_opinan(self):
        self.nadie(self.client_class())
        with override_settings(COREX_SCHEMAS_DEMO=['test']):
            self.nadie(self.c)

    def test_el_panel_se_carga_en_el_sistema(self):
        self.assertContains(self.c.get('/'), 'data-url="/opiniones/"')
