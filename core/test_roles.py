from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from asistente.acciones import ejecutar
from asistente.comun import ErrorPedido
from compras import servicios as compras
from core.models import Empleado
from productos.models import Producto, Proveedor

User = get_user_model()
SOLO_GERENCIA = ('informes', 'informes_gerencia', 'compra_nueva', 'compras_reponer', 'compras_buscar_productos', 'ingreso_stock',
                 'proveedores_list', 'categorias_list', 'producto_crear', 'medios_pago_list', 'equipo')


def persona(rol, nombre=None):
    u = User.objects.create_user(nombre or rol.lower(), password='Corralon.2026')
    Empleado.objects.create(usuario=u, rol=rol)
    return u


class Pantallas(TestCase):
    def codigo(self, usuario, nombre, *args, metodo='get'):
        self.client.force_login(usuario)
        return getattr(self.client, metodo)(reverse(nombre, args=args)).status_code

    def test_solo_gerencia_entra_donde_hay_costos(self):
        gerente = persona('ADMIN')
        otros = [persona(r) for r in ('VENDEDOR', 'CAJA', 'LOGISTICA')]
        for nombre in SOLO_GERENCIA:
            self.assertNotEqual(self.codigo(gerente, nombre), 403, nombre)
            for u in otros:
                self.assertEqual(self.codigo(u, nombre), 403, f'{u} {nombre}')
        for u in otros:
            self.client.force_login(u)
            self.assertEqual(self.client.get('/api/inventario/productos/').status_code, 403)
            self.assertEqual(self.client.get('/api/comercial/presupuestos/').status_code, 403)

    def test_cada_rol_entra_a_lo_suyo(self):
        casos = {
            'VENDEDOR': (['pos_presupuesto', 'presupuestos', 'clientes', 'ventas', 'inventario'], ['compras', 'envios_pendientes']),
            'CAJA': (['presupuestos', 'ventas', 'clientes'], ['pos_presupuesto', 'inventario', 'compras']),
            'LOGISTICA': (['inventario', 'compras', 'envios_pendientes', 'vehiculos_list', 'choferes_list'], ['presupuestos', 'ventas', 'clientes']),
        }
        for rol, (si, no) in casos.items():
            u = persona(rol)
            self.assertEqual(self.codigo(u, 'dashboard'), 200, rol)
            for nombre in si:
                self.assertEqual(self.codigo(u, nombre), 200, f'{rol} {nombre}')
            for nombre in no:
                self.assertEqual(self.codigo(u, nombre), 403, f'{rol} {nombre}')

    def test_sin_ficha_es_vendedor_y_dado_de_baja_no_entra(self):
        sin_ficha = User.objects.create_user('nuevo', password='x')
        self.assertEqual(self.codigo(sin_ficha, 'compra_nueva'), 403)
        self.assertEqual(self.codigo(sin_ficha, 'presupuestos'), 200)
        baja = persona('ADMIN', 'ex')
        Empleado.objects.filter(usuario=baja).update(activo=False)
        self.assertEqual(self.codigo(User.objects.get(pk=baja.pk), 'presupuestos'), 403)


class DepositoSinCostos(TestCase):
    def setUp(self):
        self.gerente = persona('ADMIN')
        self.deposito = persona('LOGISTICA')
        self.producto = Producto.objects.create(nombre='Cemento', costo=5000, precio=8000)
        self.compra = compras.crear_compra(Proveedor.objects.create(nombre='Loma'),
                                           [{'producto_id': self.producto.pk, 'cantidad': 10, 'costo': 4321}], self.gerente)

    def test_recibe_sin_ver_ni_cambiar_el_costo(self):
        self.client.force_login(self.deposito)
        html = self.client.get(reverse('compra_detalle', args=[self.compra.pk])).content.decode()
        self.assertNotIn('4321', html.replace('.', ''))
        self.assertNotIn('Costo sin IVA', html)
        self.assertNotIn('4321', self.client.get(reverse('compras')).content.decode().replace('.', ''))
        d = self.compra.detalles.get()
        self.client.post(reverse('compra_recibir', args=[self.compra.pk]),
                         {'version': self.compra.version, f'cantidad_{d.pk}': '10', f'costo_{d.pk}': '1', 'mantener_margen': '1'})
        self.producto.refresh_from_db()
        self.assertEqual((self.producto.costo, self.producto.precio), (4321, 8000))


class Jarvis(TestCase):
    def test_las_acciones_con_costos_son_de_gerencia(self):
        for rol in ('VENDEDOR', 'CAJA', 'LOGISTICA'):
            u = persona(rol)
            for accion in ('cambiar_precios', 'resumen_ventas', 'reponer', 'ver_compras', 'cargar_factura', 'recibir_pedido', 'pedir_a_proveedor'):
                with self.assertRaisesMessage(ErrorPedido, 'no tiene permiso'):
                    ejecutar(u, accion, {})
        with self.assertRaisesMessage(ErrorPedido, 'no tiene acceso'):
            ejecutar(User.objects.get(username='vendedor'), 'ir_a', {'destino': 'compras'})
        ejecutar(persona('ADMIN'), 'resumen_ventas', {})


class Equipo(TestCase):
    def test_gerencia_suma_y_da_de_baja(self):
        self.client.force_login(persona('ADMIN'))
        datos = {'nombre': 'Ana', 'usuario': 'ana', 'rol': 'CAJA', 'clave': 'Ladrillo-hueco-18', 'activo': 'on'}
        self.assertEqual(self.client.post(reverse('equipo_crear'), datos).status_code, 302)
        ana = User.objects.get(username='ana')
        self.assertEqual(ana.empleado_perfil.rol, 'CAJA')
        self.assertTrue(ana.check_password('Ladrillo-hueco-18'))
        datos.pop('activo'), datos.pop('clave')
        self.client.post(reverse('equipo_editar', args=[ana.pk]), datos)
        ana = User.objects.get(pk=ana.pk)
        self.assertFalse(ana.is_active)
        self.assertTrue(ana.check_password('Ladrillo-hueco-18'))

    def test_la_cuenta_principal_no_se_toca(self):
        duenio = User.objects.create_superuser('duenio', 'd@x.com', 'x')
        self.client.force_login(persona('ADMIN'))
        self.client.post(reverse('equipo_editar', args=[duenio.pk]), {'nombre': 'Otro', 'usuario': 'otro', 'rol': 'CAJA'})
        self.assertEqual(User.objects.get(pk=duenio.pk).username, 'duenio')
