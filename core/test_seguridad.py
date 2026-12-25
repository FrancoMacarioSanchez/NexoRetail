"""Permisos de la API de empleados y JSON dentro de las plantillas."""
import json

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase

from core.json_script import json_para_script
from core.models import Empleado


class EmpleadosTests(TestCase):
    url = '/api/recursos-humanos/empleados/'

    def crear(self, nombre, rol):
        return Empleado.objects.create(usuario=User.objects.create_user(nombre, password='Clave-larga-934'), rol=rol)

    def cambiar(self, quien, rol):
        self.client.force_login(quien.usuario)
        return self.client.patch(f'{self.url}{self.vendedor.pk}/', {'rol': rol}, content_type='application/json').status_code

    def test_un_vendedor_no_se_puede_hacer_administrador(self):
        self.vendedor, jefe = self.crear('vende', 'VENDEDOR'), self.crear('jefa', 'ADMIN')
        self.assertEqual(self.cambiar(self.vendedor, 'ADMIN'), 403)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.vendedor.refresh_from_db()
        self.assertEqual(self.vendedor.rol, 'VENDEDOR')
        self.assertEqual(self.cambiar(jefe, 'CAJA'), 200)


class JsonScriptTests(SimpleTestCase):
    def test_no_corta_el_script(self):
        datos = [{'nombre': '</script><img src=x onerror=alert(1)> & ñ'}]
        texto = json_para_script(datos)
        self.assertNotIn('<', texto)
        self.assertEqual(json.loads(texto), datos)
