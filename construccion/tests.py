import json
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from productos.models import Producto

from .calculo import a_unidades_de_venta, calcular_proyecto, ladrillos_por_m2
from .models import Mezcla, SolicitudObra


HUECO = {'nombre': 'Ladrillo hueco 12x18x33', 'precio': 500, 'alicuota': 21,
         'unidad_medida': 'UN', 'stock_actual': 10000,
         'largo_cm': 33, 'ancho_cm': 12, 'alto_cm': 18}
CEMENTO = {'nombre': 'Cemento 25 kg', 'precio': 6000, 'alicuota': 21,
           'unidad_medida': 'BOL', 'stock_actual': 5, 'contenido_por_unidad': 25}
CAL = {'nombre': 'Cal 25 kg', 'precio': 4000, 'alicuota': 21,
       'unidad_medida': 'BOL', 'stock_actual': 100, 'contenido_por_unidad': 25}
ARENA = {'nombre': 'Arena x m3', 'precio': 30000, 'alicuota': 21,
         'unidad_medida': 'M3', 'stock_actual': 50}
PIEDRA = {'nombre': 'Piedra bolsón 1 m3', 'precio': 50000, 'alicuota': 21,
          'unidad_medida': 'UN', 'stock_actual': 50, 'contenido_por_unidad': 1}
CERAMICO = {'nombre': 'Cerámico 45x45', 'precio': 15000, 'alicuota': 21,
            'unidad_medida': 'UN', 'stock_actual': 100, 'rendimiento_m2': 2.03}
PINTURA = {'nombre': 'Látex 20 L', 'precio': 80000, 'alicuota': 21,
           'unidad_medida': 'UN', 'stock_actual': 3, 'rendimiento_m2': 200}
HIERRO = {'nombre': 'Hierro Ø8 x 12 m', 'precio': 9000, 'alicuota': 21,
          'unidad_medida': 'UN', 'stock_actual': 100, 'peso_kg': 4.74}

PRODUCTOS = {1: HUECO, 2: CEMENTO, 3: CAL, 4: ARENA, 5: PIEDRA,
             6: CERAMICO, 7: PINTURA, 8: HIERRO}
MEZCLAS = {
    1: {'nombre': 'Asiento', 'uso': 'MAMPOSTERIA', 'cemento_kg_m3': 95,
        'cal_kg_m3': 160, 'arena_m3_m3': 1.10, 'piedra_m3_m3': 0},
    2: {'nombre': 'H21', 'uso': 'HORMIGON', 'cemento_kg_m3': 350,
        'cal_kg_m3': 0, 'arena_m3_m3': 0.6, 'piedra_m3_m3': 0.8},
}
BASICOS = {'CEMENTO': 2, 'CAL': 3, 'ARENA': 4, 'PIEDRA': 5}


class LadrillosPorM2Test(SimpleTestCase):

    def test_hueco_de_soga(self):
        por_m2, espesor, mortero = ladrillos_por_m2(33, 12, 18, 1.5)
        self.assertAlmostEqual(por_m2, 14.86, places=2)
        self.assertEqual(espesor, 12)
        self.assertAlmostEqual(mortero, 0.0141, places=3)

    def test_comun_de_soga_y_tizon(self):
        soga, esp_soga, _ = ladrillos_por_m2(24, 12, 5, 1.5, 'soga')
        tizon, esp_tizon, _ = ladrillos_por_m2(24, 12, 5, 1.5, 'tizon')
        self.assertAlmostEqual(soga, 60.33, places=2)
        self.assertEqual(esp_soga, 12)
        self.assertEqual(esp_tizon, 24)
        self.assertGreater(tizon, soga)


class CalcularProyectoTest(SimpleTestCase):

    def calcular(self, *elementos, basicos=BASICOS):
        return calcular_proyecto({'basicos': basicos, 'elementos': list(elementos)},
                                 PRODUCTOS, MEZCLAS)

    def material(self, res, rol):
        return next(m for m in res['materiales'] if m['rol'] == rol)

    def test_muro_calcula_ladrillos_y_mezcla(self):
        res = self.calcular({'tipo': 'MURO', 'largo': 4, 'alto': 2.5,
                             'aberturas': 0, 'ladrillo_id': 1, 'desperdicio': 0})
        el = res['elementos'][0]
        self.assertEqual(el['metricas']['superficie_m2'], 10)
        self.assertEqual(self.material(res, 'LADRILLO')['unidades'], 149)  # 148.6 -> 149
        # 10 m² × 0.0141 m³/m² × 95 kg = 13.4 kg -> 1 bolsa de 25
        self.assertEqual(self.material(res, 'CEMENTO')['unidades'], 1)
        self.assertTrue(self.material(res, 'ARENA')['fraccionable'])
        self.assertEqual(el['advertencias'], [])

    def test_desperdicio_y_aberturas(self):
        res = self.calcular({'tipo': 'MURO', 'largo': 4, 'alto': 2.5,
                             'aberturas': 2, 'ladrillo_id': 1, 'desperdicio': 10})
        self.assertEqual(res['elementos'][0]['metricas']['superficie_m2'], 8)
        self.assertEqual(self.material(res, 'LADRILLO')['unidades'], 131)  # 8×14.86×1.1=130.8

    def test_sumar_materiales_de_varios_elementos(self):
        muro = {'tipo': 'MURO', 'largo': 4, 'alto': 2.5, 'ladrillo_id': 1, 'desperdicio': 0}
        res = self.calcular(muro, dict(muro))
        self.assertEqual(self.material(res, 'LADRILLO')['unidades'], 298)

    def test_losa_con_hierro(self):
        res = self.calcular({'tipo': 'HORMIGON', 'largo': 5, 'ancho': 4,
                             'espesor_cm': 12, 'hierro_kg_m3': 80, 'hierro_id': 8,
                             'desperdicio': 0})
        self.assertAlmostEqual(res['elementos'][0]['metricas']['volumen_m3'], 2.4)
        self.assertEqual(self.material(res, 'CEMENTO')['unidades'], 34)  # 840 kg / 25
        self.assertEqual(self.material(res, 'PIEDRA')['unidades'], 2)    # 1.92 m³
        self.assertEqual(self.material(res, 'HIERRO')['unidades'], 41)   # 192 kg / 4.74
        self.assertFalse(self.material(res, 'CEMENTO')['stock_suficiente'])

    def test_piso_y_pintura(self):
        res = self.calcular(
            {'tipo': 'PISO', 'largo': 4, 'ancho': 3, 'ceramico_id': 6, 'desperdicio': 10},
            {'tipo': 'PINTURA', 'largo': 10, 'alto': 2.6, 'manos': 2, 'pintura_id': 7,
             'desperdicio': 0},
        )
        self.assertEqual(self.material(res, 'CERAMICO')['unidades'], 7)  # 13.2 / 2.03
        self.assertEqual(self.material(res, 'PINTURA')['unidades'], 1)   # 52 m² / 200

    def test_avisa_material_sin_producto(self):
        res = self.calcular({'tipo': 'MURO', 'largo': 4, 'alto': 2.5, 'ladrillo_id': 1},
                            basicos={})
        textos = ' '.join(res['elementos'][0]['advertencias'])
        self.assertIn('cemento', textos)
        self.assertEqual([m['rol'] for m in res['materiales']], ['LADRILLO'])

    def test_ladrillo_sin_medidas(self):
        productos = dict(PRODUCTOS)
        productos[9] = {'nombre': 'Ladrillo sin medidas', 'precio': 1}
        res = calcular_proyecto({'elementos': [{'tipo': 'MURO', 'largo': 3, 'alto': 2,
                                                 'ladrillo_id': 9}]}, productos, MEZCLAS)
        self.assertIn('medidas', res['elementos'][0]['advertencias'][0])
        self.assertEqual(res['materiales'], [])

    def test_totales_con_iva(self):
        res = self.calcular({'tipo': 'PINTURA', 'largo': 10, 'alto': 2.6, 'manos': 2,
                             'pintura_id': 7, 'desperdicio': 0})
        self.assertEqual(res['totales'], {'neto': 80000.0, 'iva': 16800.0, 'total': 96800.0})

    def test_entradas_invalidas_no_rompen(self):
        res = self.calcular({'tipo': 'MURO', 'largo': 'abc', 'alto': '2,5',
                             'ladrillo_id': 'x'})
        self.assertEqual(res['elementos'][0]['metricas']['superficie_m2'], 0)


class AberturasTest(SimpleTestCase):

    def test_lista_de_aberturas_descuenta_area(self):
        res = calcular_proyecto({'elementos': [{
            'tipo': 'PINTURA', 'largo': 4, 'alto': 2.5, 'manos': 1, 'desperdicio': 0,
            'aberturas': [
                {'tipo': 'PUERTA', 'ancho': 0.8, 'alto': 2, 'x': 0.5, 'y': 0},
                {'tipo': 'VENTANA', 'ancho': 1.2, 'alto': 1, 'x': 2, 'y': 1},
            ]}]}, PRODUCTOS, MEZCLAS)
        m = res['elementos'][0]['metricas']
        self.assertAlmostEqual(m['aberturas_m2'], 2.8)
        self.assertAlmostEqual(m['superficie_m2'], 7.2)
        self.assertEqual(m['aberturas'], 2)

    def test_aberturas_superpuestas_no_se_descuentan_dos_veces(self):
        from .calculo import area_aberturas, normalizar_aberturas
        huecos = normalizar_aberturas([
            {'ancho': 2, 'alto': 2, 'x': 0, 'y': 0},
            {'ancho': 2, 'alto': 2, 'x': 1, 'y': 1},
        ], 10, 3)
        self.assertAlmostEqual(area_aberturas(huecos), 7)

    def test_abertura_se_recorta_al_muro(self):
        from .calculo import area_aberturas, normalizar_aberturas
        huecos = normalizar_aberturas([{'ancho': 3, 'alto': 3, 'x': 2, 'y': 0},
                                       {'ancho': 1, 'alto': 1, 'x': 9, 'y': 0}], 4, 2.5)
        self.assertEqual(len(huecos), 1)
        self.assertAlmostEqual(area_aberturas(huecos), 2 * 2.5)


class UnidadesDeVentaTest(SimpleTestCase):

    def test_producto_sin_contenido_pide_dato(self):
        unidades, _, adv = a_unidades_de_venta('CEMENTO', {'nombre': 'Cemento',
                                                           'unidad_medida': 'BOL'}, 30)
        self.assertIsNone(unidades)
        self.assertIn('kg por bolsa', adv)

    def test_venta_por_kg_es_fraccionable(self):
        unidades, fracc, _ = a_unidades_de_venta('CEMENTO', {'unidad_medida': 'KG'}, 12.341)
        self.assertEqual(unidades, 12.35)
        self.assertTrue(fracc)


class VistasTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user('caja', password='x')
        self.client.force_login(self.user)
        self.ladrillo = Producto.objects.create(
            nombre='Hueco 12x18x33', precio=Decimal('500'), rol_construccion='LADRILLO',
            largo_cm=33, ancho_cm=12, alto_cm=18)
        Producto.objects.create(nombre='Tornillo', precio=1)

    def test_mezclas_precargadas(self):
        self.assertTrue(Mezcla.objects.filter(uso='MAMPOSTERIA').exists())
        self.assertTrue(Mezcla.objects.filter(uso='HORMIGON').exists())

    def test_pagina_lista_solo_productos_de_obra(self):
        r = self.client.get(reverse('obra_previsualizador'))
        self.assertEqual(r.status_code, 200)
        nombres = [p['nombre'] for p in r.context['productos_json']]
        self.assertEqual(nombres, ['Hueco 12x18x33'])

    def test_endpoint_calcular(self):
        body = {'elementos': [{'tipo': 'MURO', 'largo': 4, 'alto': 2.5,
                               'ladrillo_id': self.ladrillo.id, 'desperdicio': 0}]}
        r = self.client.post(reverse('obra_calcular'), json.dumps(body),
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['materiales'][0]['unidades'], 149)

    def test_endpoint_rechaza_json_invalido(self):
        r = self.client.post(reverse('obra_calcular'), 'no-json',
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)

    def test_pagina_mezclas(self):
        r = self.client.get(reverse('obra_mezclas'))
        self.assertEqual(r.status_code, 200)


class CalculadoraPublicaTest(TestCase):

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.ladrillo = Producto.objects.create(
            nombre='Hueco 12x18x33', precio=Decimal('500'), costo=Decimal('300'), stock_actual=7,
            rol_construccion='LADRILLO', largo_cm=33, ancho_cm=12, alto_cm=18)
        self.proyecto = {'elementos': [{'tipo': 'MURO', 'largo': 4, 'alto': 2.5, 'desperdicio': 0,
                                        'ladrillo_id': self.ladrillo.id,
                                        'aberturas': [{'tipo': 'PUERTA', 'ancho': 0.8, 'alto': 2, 'x': 1, 'y': 0}]}]}

    def test_pagina_publica_sin_login_y_sin_precios(self):
        r = self.client.get(reverse('calculadora_publica'))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('precio', r.context['productos_json'][0])
        self.assertNotIn('stock_actual', r.context['productos_json'][0])
        self.assertNotIn('500', r.content.decode().split('id="data-productos"')[1].split('</script>')[0])

    def test_calcular_publico_no_devuelve_precios(self):
        r = self.client.post(reverse('calculadora_publica_calcular'), json.dumps(self.proyecto),
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertNotIn('totales', data)
        m = data['materiales'][0]
        for campo in ('precio', 'subtotal', 'subtotal_con_iva', 'stock', 'alicuota'):
            self.assertNotIn(campo, m)
        self.assertEqual(m['unidades'], 125)  # (10 - 1,6) m² x 14,86

    def test_solicitud_se_guarda_y_valida(self):
        url = reverse('calculadora_publica_solicitar')
        r = self.client.post(url, json.dumps({'nombre': 'Ana', 'proyecto': self.proyecto}), content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('contacto', r.json()['errores'])

        r = self.client.post(url, json.dumps({'nombre': 'Ana', 'telefono': '11 5555-5555', 'proyecto': self.proyecto}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        s = SolicitudObra.objects.get()
        self.assertEqual(s.nombre, 'Ana')
        self.assertEqual(s.materiales[0]['unidades'], 125)
        self.assertNotIn('precio', s.materiales[0])

    def test_campo_trampa_no_guarda(self):
        r = self.client.post(reverse('calculadora_publica_solicitar'),
                             json.dumps({'nombre': 'Bot', 'telefono': '1', 'sitio_web': 'http://spam', 'proyecto': self.proyecto}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(SolicitudObra.objects.exists())

    def test_limite_por_ip(self):
        from django.core.cache import cache
        cache.clear()
        url = reverse('calculadora_publica_solicitar')
        body = json.dumps({'nombre': 'Ana', 'telefono': '1', 'proyecto': self.proyecto})
        codigos = [self.client.post(url, body, content_type='application/json').status_code for _ in range(7)]
        self.assertEqual(codigos.count(200), 5)
        self.assertEqual(codigos[-1], 429)

    def test_bandeja_interna(self):
        SolicitudObra.objects.create(nombre='Ana', telefono='1', proyecto=self.proyecto,
                                     materiales=[{'producto_id': self.ladrillo.id, 'nombre': 'Hueco', 'unidades': 10}])
        user = User.objects.create_user('caja', password='x')
        self.assertEqual(self.client.get(reverse('obra_solicitudes')).status_code, 302)
        self.client.force_login(user)
        r = self.client.get(reverse('obra_solicitudes'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context['solicitudes'][0]['items_pos'][0]['precio'], 500.0)
        s = SolicitudObra.objects.get()
        self.client.post(reverse('obra_solicitud_estado', args=[s.pk]), {'estado': 'CONTACTADA', 'notas_internas': 'Llamar'})
        s.refresh_from_db()
        self.assertEqual((s.estado, s.notas_internas), ('CONTACTADA', 'Llamar'))


class InformePdfTest(TestCase):

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.user = User.objects.create_user('caja', password='x')
        self.lad = Producto.objects.create(nombre='Hueco 12x18x33', precio=500, rol_construccion='LADRILLO',
                                           largo_cm=33, ancho_cm=12, alto_cm=18)
        self.proyecto = {'elementos': [
            {'id': 'a', 'tipo': 'MURO', 'nombre': 'Medianera', 'largo': 4, 'alto': 2.6, 'ladrillo_id': self.lad.id,
             'aberturas': [{'tipo': 'PUERTA', 'ancho': 0.8, 'alto': 2.05, 'x': 0.6, 'y': 0},
                           {'tipo': 'VENTANA', 'ancho': 1.2, 'alto': 1.1, 'x': 2.2, 'y': 0.9}]},
            {'id': 'b', 'tipo': 'HORMIGON', 'largo': 5, 'ancho': 4, 'espesor_cm': 12, 'hierro_kg_m3': 80},
            {'id': 'c', 'tipo': 'PISO', 'largo': 4, 'ancho': 3, 'colocacion': 'trabada'},
            {'id': 'd', 'tipo': 'REVOQUE', 'largo': 4, 'alto': 2.6, 'caras': '2', 'fino': False},
            {'id': 'e', 'tipo': 'PINTURA', 'largo': 4, 'alto': 2.6, 'manos': 2, 'color': '#fca5a5'},
            {'id': 'f', 'tipo': 'CONTRAPISO', 'largo': 4, 'ancho': 3},
        ]}

    def test_informe_interno_pdf(self):
        url = reverse('obra_informe')
        self.assertEqual(self.client.post(url, '{}', content_type='application/json').status_code, 302)
        self.client.force_login(self.user)
        r = self.client.post(url, json.dumps({'proyecto': self.proyecto}), content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/pdf')
        self.assertTrue(r.content.startswith(b'%PDF'))
        r = self.client.post(url, json.dumps({'proyecto': {'elementos': []}}), content_type='application/json')
        self.assertEqual(r.status_code, 400)

    def test_informe_publico_pdf_sin_login(self):
        r = self.client.post(reverse('calculadora_publica_informe'), json.dumps({'proyecto': self.proyecto}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b'%PDF'))

    def test_contenido_del_informe(self):
        from .calculo import calcular_proyecto
        from .informe_pdf import generar_informe
        res = calcular_proyecto(self.proyecto, {self.lad.id: {'nombre': 'Hueco', 'largo_cm': 33, 'ancho_cm': 12,
                                                             'alto_cm': 18, 'precio': 500, 'alicuota': 21}}, {})
        pdf = generar_informe(self.proyecto, res, {}, {}, comercio='Corralón Test', con_precios=False)
        self.assertTrue(pdf.startswith(b'%PDF'))

    def test_presupuesto_guarda_obra_y_descarga_informe(self):
        from sales.models import Cliente, Presupuesto
        self.client.force_login(self.user)
        cli = Cliente.objects.create(nombre='Ana', cuit='20111111112')
        body = {'cliente_id': cli.id, 'detalles': [{'producto_id': self.lad.id, 'cantidad': 125}], 'obra': self.proyecto}
        r = self.client.post(reverse('pos_presupuesto'), json.dumps(body), content_type='application/json')
        self.assertEqual(r.json()['status'], 'success')
        p = Presupuesto.objects.get()
        self.assertEqual(len(p.obra['proyecto']['elementos']), 6)
        self.assertTrue(p.obra['resultado']['materiales'])
        r = self.client.get(reverse('presupuesto_detalle', args=[p.pk]))
        self.assertContains(r, reverse('obra_informe_presupuesto', args=[p.pk]))
        r = self.client.get(reverse('obra_informe_presupuesto', args=[p.pk]))
        self.assertEqual(r['Content-Type'], 'application/pdf')

    def test_presupuesto_sin_obra_no_tiene_informe(self):
        from sales.models import Cliente, Presupuesto
        self.client.force_login(self.user)
        p = Presupuesto.objects.create(cliente=Cliente.objects.create(nombre='X', cuit='1'))
        self.assertEqual(self.client.get(reverse('obra_informe_presupuesto', args=[p.pk])).status_code, 404)
