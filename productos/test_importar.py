import io
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from openpyxl import Workbook

from .importar import numero
from .models import Categoria, Producto


class Numeros(SimpleTestCase):
    def test_formatos_argentinos(self):
        for texto, esperado in (('1.234,56', '1234.56'), ('$ 1.500', '1500'), ('12.5', '12.5'), ('1,234.50', '1234.50'), (99.9, '99.9'), ('21%', '21')):
            self.assertEqual(numero(texto), Decimal(esperado), texto)
        self.assertIsNone(numero(' '))
        for malo in ('consultar', 'NaN', 'Infinity'):
            with self.assertRaises(ValueError):
                numero(malo)


class Importar(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser('duenio', 'd@x.com', 'x'))
        self.url = reverse('importar_productos')
        self.cemento = Producto.objects.create(sku='7790001', nombre='Cemento', costo=100, precio=200, alicuota=21, stock_actual=5)

    def subir(self, contenido, nombre='lista.csv', **extra):
        if isinstance(contenido, str):
            contenido = contenido.encode('latin-1')
        return self.client.post(self.url, {'archivo': SimpleUploadedFile(nombre, contenido), **extra})

    def confirmar(self):
        return self.client.post(self.url, {'confirmar': '1'})

    def test_excel_con_titulo_arriba_crea_y_actualiza(self):
        libro = Workbook()
        hoja = libro.active
        for fila in (['Lista de julio'], ['Código', 'Descripción', 'Costo', 'Precio de venta', 'IVA', 'Stock', 'Rubro', 'Unidad'],
                     [7790001.0, 'Cemento', 150, 300, 0.21, 99, 'Gruesa', 'Bolsa'], ['A-2', 'Arena', '1.000,50', '2.000', 10.5, 7, 'gruesa', 'm3']):
            hoja.append(fila)
        b = io.BytesIO(); libro.save(b)
        r = self.subir(b.getvalue(), 'lista.xlsx')
        self.assertEqual((r.context['plan']['nuevos'], r.context['plan']['actualizados'], r.context['plan']['errores']), (1, 1, []))
        self.cemento.refresh_from_db()
        self.assertEqual(self.cemento.precio, 200)      # todavía no se guardó
        self.confirmar()
        self.cemento.refresh_from_db()
        self.assertEqual((self.cemento.precio, self.cemento.costo, self.cemento.stock_actual, self.cemento.unidad_medida), (300, 150, 5, 'BOL'))
        arena = Producto.objects.get(sku='A-2')
        self.assertEqual((arena.costo, arena.precio, arena.stock_actual, arena.alicuota), (Decimal('1000.50'), 2000, 7, Decimal('10.50')))
        self.assertEqual(Categoria.objects.count(), 1)
        self.assertEqual(self.confirmar().url, self.url)      # confirmar dos veces no repite

    def test_lista_de_precios_con_iva_solo_toca_el_precio(self):
        self.subir('Codigo;Precio\n7790001;$ 1.210,00\n', con_iva='on')
        self.confirmar()
        self.cemento.refresh_from_db()
        self.assertEqual((self.cemento.precio, self.cemento.costo, self.cemento.nombre), (1000, 100, 'Cemento'))

    def test_errores_por_fila_no_frenan_al_resto(self):
        r = self.subir('Código;Nombre;Precio;IVA\nX1;Uno;10;21\nX1;Otro;11;21\nX2;Dos;consultar;21\nX3;;5;21\nX4;Cuatro;5;19\n')
        self.assertEqual(len(r.context['plan']['errores']), 4)
        self.confirmar()
        self.assertEqual(Producto.objects.count(), 2)

    def test_archivo_sin_titulos_o_de_otro_tipo(self):
        self.assertContains(self.subir('1;2;3\n4;5;6'), 'No encontramos los títulos')
        self.assertContains(self.subir('x', 'foto.pdf'), '.xlsx o .csv')
        self.assertEqual(self.client.get(reverse('plantilla_productos')).status_code, 200)
