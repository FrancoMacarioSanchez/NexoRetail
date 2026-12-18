"""Catálogo inventado del corralón demo (seed_demo).

Cada producto: (nombre, precio sin IVA, unidad, stock inicial, datos de obra opcionales).
Los datos de obra usan los campos del Previsualizador (rol_construccion, medidas, contenido, rendimiento).
"""

CATALOGO = {
    "Obra gruesa": {
        "Ladrillos y bloques": [
            ("Ladrillo común 5x12x24", 210, "UN", 18000, dict(rol_construccion="LADRILLO", largo_cm=24, ancho_cm=12, alto_cm=5, peso_kg=2.2)),
            ("Ladrillo hueco 8x18x33", 690, "UN", 6000, dict(rol_construccion="LADRILLO", largo_cm=33, ancho_cm=8, alto_cm=18, peso_kg=3.9)),
            ("Ladrillo hueco 12x18x33", 820, "UN", 8000, dict(rol_construccion="LADRILLO", largo_cm=33, ancho_cm=12, alto_cm=18, peso_kg=5.2)),
            ("Ladrillo hueco 18x18x33", 1150, "UN", 4000, dict(rol_construccion="LADRILLO", largo_cm=33, ancho_cm=18, alto_cm=18, peso_kg=7.1)),
            ("Bloque de hormigón 20x20x40", 1650, "UN", 2500, dict(rol_construccion="LADRILLO", largo_cm=40, ancho_cm=20, alto_cm=20, peso_kg=14)),
            ("Ladrillo portante 12x19x33", 1250, "UN", 3000, dict(rol_construccion="LADRILLO", largo_cm=33, ancho_cm=12, alto_cm=19, peso_kg=6.8)),
            ("Bloque de hormigón celular 15x25x50", 4300, "UN", 900, dict(rol_construccion="LADRILLO", largo_cm=50, ancho_cm=15, alto_cm=25, peso_kg=9.5)),
        ],
        "Cementos y cales": [
            ("Cemento portland 50 kg", 9800, "BOL", 600, dict(rol_construccion="CEMENTO", contenido_por_unidad=50, peso_kg=50)),
            ("Cemento portland 25 kg", 5300, "BOL", 300, dict(rol_construccion="CEMENTO", contenido_por_unidad=25, peso_kg=25)),
            ("Cemento de albañilería 40 kg", 7100, "BOL", 400, dict(rol_construccion="CEMENTO", contenido_por_unidad=40, peso_kg=40)),
            ("Cal hidráulica 25 kg", 4200, "BOL", 500, dict(rol_construccion="CAL", contenido_por_unidad=25, peso_kg=25)),
            ("Cal aérea hidratada 20 kg", 3600, "BOL", 300, dict(rol_construccion="CAL", contenido_por_unidad=20, peso_kg=20)),
            ("Plasticor 40 kg", 7600, "BOL", 250, dict(peso_kg=40)),
            ("Hidrófugo 10 L", 9200, "UN", 80, {}),
            ("Adhesivo para ladrillo hueco 30 kg", 6900, "BOL", 150, dict(peso_kg=30)),
        ],
        "Áridos": [
            ("Arena gruesa a granel", 38000, "M3", 120, dict(rol_construccion="ARENA", contenido_por_unidad=1)),
            ("Arena fina a granel", 41000, "M3", 80, dict(rol_construccion="ARENA", contenido_por_unidad=1)),
            ("Bolsón de arena 1 m³", 46000, "UN", 60, dict(rol_construccion="ARENA", contenido_por_unidad=1)),
            ("Piedra partida 6-20 a granel", 52000, "M3", 70, dict(rol_construccion="PIEDRA", contenido_por_unidad=1)),
            ("Bolsón de piedra 1 m³", 58000, "UN", 40, dict(rol_construccion="PIEDRA", contenido_por_unidad=1)),
            ("Canto rodado a granel", 49000, "M3", 30, dict(rol_construccion="PIEDRA", contenido_por_unidad=1)),
            ("Cascote a granel", 18000, "M3", 50, dict(rol_construccion="PIEDRA", contenido_por_unidad=1)),
            ("Tosca a granel", 22000, "M3", 60, {}),
        ],
        "Hierros y mallas": [
            ("Hierro aletado 6 mm x 12 m", 5200, "UN", 800, dict(rol_construccion="HIERRO", peso_kg=2.66)),
            ("Hierro aletado 8 mm x 12 m", 8900, "UN", 900, dict(rol_construccion="HIERRO", peso_kg=4.74)),
            ("Hierro aletado 10 mm x 12 m", 13800, "UN", 600, dict(rol_construccion="HIERRO", peso_kg=7.4)),
            ("Hierro aletado 12 mm x 12 m", 19800, "UN", 400, dict(rol_construccion="HIERRO", peso_kg=10.66)),
            ("Malla sima 15x15 4,2 mm (2x6 m)", 36000, "UN", 120, dict(peso_kg=20)),
            ("Alambre de atar recocido 1 kg", 3400, "KG", 200, {}),
            ("Estribo armado 10x15", 950, "UN", 1500, {}),
            ("Clavos punta París 2\" x kg", 4100, "KG", 150, {}),
        ],
    },
    "Terminaciones": {
        "Cerámicos y porcelanatos": [
            ("Cerámico piso 45x45 gris (caja 2,03 m²)", 21500, "UN", 300, dict(rol_construccion="CERAMICO", largo_cm=45, ancho_cm=45, rendimiento_m2=2.03)),
            ("Cerámico pared 30x60 blanco (caja 1,62 m²)", 19800, "UN", 220, dict(rol_construccion="CERAMICO", largo_cm=60, ancho_cm=30, rendimiento_m2=1.62)),
            ("Porcelanato 60x60 símil cemento (caja 1,44 m²)", 33500, "UN", 180, dict(rol_construccion="CERAMICO", largo_cm=60, ancho_cm=60, rendimiento_m2=1.44)),
            ("Porcelanato 20x120 símil madera (caja 1,44 m²)", 39800, "UN", 120, dict(rol_construccion="CERAMICO", largo_cm=120, ancho_cm=20, rendimiento_m2=1.44)),
            ("Cerámico exterior antideslizante 36x36 (caja 2 m²)", 23900, "UN", 140, dict(rol_construccion="CERAMICO", largo_cm=36, ancho_cm=36, rendimiento_m2=2)),
            ("Pegamento cerámico 30 kg", 8200, "BOL", 300, dict(rol_construccion="ADHESIVO", rendimiento_m2=5, peso_kg=30)),
            ("Pegamento porcelanato 30 kg", 12400, "BOL", 200, dict(rol_construccion="ADHESIVO", rendimiento_m2=4.5, peso_kg=30)),
            ("Pastina gris 5 kg", 4900, "BOL", 160, dict(rol_construccion="PASTINA", rendimiento_m2=10, peso_kg=5)),
            ("Pastina blanca 1 kg", 1500, "BOL", 200, dict(rol_construccion="PASTINA", rendimiento_m2=2, peso_kg=1)),
            ("Crucetas niveladoras x 100", 2100, "PACK", 120, {}),
        ],
        "Pinturas": [
            ("Látex interior blanco 20 L", 68000, "UN", 60, dict(rol_construccion="PINTURA", contenido_por_unidad=20, rendimiento_m2=200)),
            ("Látex interior blanco 4 L", 16500, "UN", 90, dict(rol_construccion="PINTURA", contenido_por_unidad=4, rendimiento_m2=40)),
            ("Látex exterior 20 L", 89000, "UN", 40, dict(rol_construccion="PINTURA", contenido_por_unidad=20, rendimiento_m2=180)),
            ("Impermeabilizante techos 20 kg", 79000, "UN", 50, dict(rol_construccion="PINTURA", contenido_por_unidad=20, rendimiento_m2=20)),
            ("Fijador sellador 4 L", 12800, "UN", 50, {}),
            ("Esmalte sintético 1 L", 11900, "UN", 70, {}),
            ("Enduido plástico 4 L", 8900, "UN", 60, {}),
            ("Rodillo lana 22 cm", 6200, "UN", 50, {}),
            ("Pincel n.º 20", 2900, "UN", 80, {}),
        ],
        "Yeso y placas": [
            ("Placa de yeso 12,5 mm 1,20x2,40", 14900, "UN", 300, {}),
            ("Placa de yeso verde (húmedo) 12,5 mm", 19800, "UN", 120, {}),
            ("Perfil solera 35 mm x 2,60 m", 3600, "UN", 600, {}),
            ("Perfil montante 34 mm x 2,60 m", 3900, "UN", 600, {}),
            ("Masilla para juntas 32 kg", 23500, "UN", 80, {}),
            ("Cinta de papel 75 m", 2600, "UN", 120, {}),
            ("Tornillo T1 punta aguja x 1000", 9200, "PACK", 60, {}),
            ("Yeso blanco 25 kg", 6400, "BOL", 150, {}),
        ],
    },
    "Instalaciones": {
        "Sanitarios": [
            ("Caño PVC 110 mm x 4 m", 21500, "UN", 150, {}),
            ("Caño PVC 63 mm x 4 m", 12900, "UN", 150, {}),
            ("Caño PVC 40 mm x 4 m", 7800, "UN", 200, {}),
            ("Codo PVC 110 a 90°", 3900, "UN", 300, {}),
            ("Ramal PVC 110 a 45°", 5600, "UN", 200, {}),
            ("Caño termofusión 20 mm x 4 m", 4900, "UN", 300, {}),
            ("Caño termofusión 25 mm x 4 m", 7200, "UN", 250, {}),
            ("Codo termofusión 20 mm", 450, "UN", 800, {}),
            ("Tanque de agua 1000 L tricapa", 245000, "UN", 15, {}),
            ("Llave de paso 3/4\"", 14500, "UN", 80, {}),
            ("Inodoro largo con mochila", 189000, "UN", 12, {}),
            ("Pileta de cocina acero 52x32", 92000, "UN", 15, {}),
            ("Grifería monocomando cocina", 118000, "UN", 10, {}),
        ],
        "Electricidad": [
            ("Cable unipolar 2,5 mm² x 100 m", 69000, "UN", 60, {}),
            ("Cable unipolar 1,5 mm² x 100 m", 46000, "UN", 60, {}),
            ("Caño corrugado 3/4\" x 25 m", 9800, "UN", 120, {}),
            ("Caja octogonal chapa", 790, "UN", 500, {}),
            ("Caja rectangular 5x10", 620, "UN", 800, {}),
            ("Tomacorriente doble con tapa", 6900, "UN", 300, {}),
            ("Interruptor termomagnético 2x20 A", 14800, "UN", 80, {}),
            ("Disyuntor diferencial 2x40 A", 46000, "UN", 40, {}),
            ("Tablero 8 módulos", 18900, "UN", 40, {}),
            ("Lámpara LED 12 W", 2900, "UN", 300, {}),
        ],
        "Gas": [
            ("Caño epoxi 3/4\" x 6,4 m", 38900, "UN", 50, {}),
            ("Llave de gas 1/2\" con campana", 18500, "UN", 40, {}),
            ("Regulador de gas envasado", 21000, "UN", 30, {}),
        ],
    },
    "Techos y aberturas": {
        "Chapas y aislantes": [
            ("Chapa sinusoidal galvanizada C25 x 3 m", 39000, "UN", 200, {}),
            ("Chapa trapezoidal prepintada negra x 4 m", 62000, "UN", 120, {}),
            ("Membrana asfáltica 4 mm (rollo 10 m²)", 49000, "UN", 120, {}),
            ("Membrana con aluminio 4 mm (rollo 10 m²)", 56000, "UN", 90, {}),
            ("Aislante doble aluminio 10 mm (rollo 20 m²)", 44000, "UN", 60, {}),
            ("Tirante pino 2x4\" x 4 m", 11900, "UN", 200, {}),
            ("Tornillo autoperforante con arandela x 100", 7800, "PACK", 100, {}),
            ("Cumbrera galvanizada x 2 m", 12800, "UN", 60, {}),
        ],
        "Aberturas": [
            ("Puerta placa interior 70 cm", 98000, "UN", 25, {}),
            ("Puerta de chapa exterior 80 cm", 285000, "UN", 10, {}),
            ("Ventana aluminio 1,00x1,10", 178000, "UN", 12, {}),
            ("Ventana aluminio 1,50x1,10", 236000, "UN", 8, {}),
            ("Marco de chapa 70 cm", 54000, "UN", 30, {}),
            ("Cerradura de embutir", 21500, "UN", 40, {}),
        ],
    },
    "Herramientas y ferretería": {
        "Herramientas": [
            ("Carretilla 90 L rueda neumática", 98000, "UN", 20, {}),
            ("Pala ancha mango largo", 21000, "UN", 40, {}),
            ("Cuchara de albañil 8\"", 9800, "UN", 60, {}),
            ("Nivel de aluminio 60 cm", 15900, "UN", 40, {}),
            ("Balde de albañil 12 L", 3900, "UN", 120, {}),
            ("Fratacho plástico", 5200, "UN", 60, {}),
            ("Plomada 500 g", 7600, "UN", 30, {}),
            ("Hormigonera 130 L", 590000, "UN", 4, {}),
            ("Amoladora 115 mm 850 W", 89000, "UN", 10, {}),
            ("Disco de corte 115 mm", 1900, "UN", 300, {}),
            ("Cinta métrica 5 m", 6900, "UN", 60, {}),
        ],
        "Fijaciones": [
            ("Tarugos 8 mm x 100", 3900, "PACK", 120, {}),
            ("Tornillos 8x50 x 100", 6200, "PACK", 100, {}),
            ("Silicona transparente 280 ml", 5900, "UN", 120, {}),
            ("Espuma de poliuretano 500 ml", 11900, "UN", 60, {}),
            ("Sellador poliuretánico 400 g", 9800, "UN", 50, {}),
        ],
    },
}

PROVEEDORES = [
    ("Ladrillera del Oeste S.A.", "30715551112", "0220 448-1100", "Ruta 3 km 45, Marcos Paz"),
    ("Cementera Pampeana", "30716662223", "011 4801-2200", "Parque Industrial, Olavarría"),
    ("Áridos San Pedro", "30717773334", "03329 42-3300", "Puerto San Pedro"),
    ("Aceros Rosario SRL", "30718884445", "0341 455-4400", "Av. Circunvalación 2500, Rosario"),
    ("Distribuidora Terminaciones Sur", "30719995556", "011 4220-5500", "Av. Mitre 1500, Avellaneda"),
    ("Sanitarios y Electricidad Norte", "30711116667", "011 4740-6600", "Panamericana km 28, Pacheco"),
]
PROVEEDOR_DE = {
    "Ladrillos y bloques": 0, "Cementos y cales": 1, "Áridos": 2, "Hierros y mallas": 3,
    "Cerámicos y porcelanatos": 4, "Pinturas": 4, "Yeso y placas": 4, "Sanitarios": 5, "Electricidad": 5,
    "Gas": 5, "Chapas y aislantes": 3, "Aberturas": 4, "Herramientas": 5, "Fijaciones": 5,
}

CLIENTES = [
    # (nombre, apellido, condición fiscal, cuit, dirección de obra)
    ("Constructora", "Del Plata SRL", "RI", "30710010011", "Obra: Av. Libertador 4200, Vicente López"),
    ("Desarrollos", "Urbanos Norte SA", "RI", "30710020022", "Obra: Belgrano 850, San Isidro"),
    ("Arq. Mariana", "Quiroga", "MT", "27280030033", "Obra: Mitre 1240, Tigre"),
    ("Maestro mayor", "Raúl Ferreyra", "MT", "20250040044", "Obra: Lavalle 320, San Fernando"),
    ("Cooperativa", "Techo Propio Ltda", "EX", "30710050055", "Barrio Las Rosas, Lote 14, Pilar"),
    ("Juan", "Pereyra", "CF", "20300060066", "Los Aromos 455, Escobar"),
    ("Carla", "Benítez", "CF", "27320070077", "San Martín 1890, Garín"),
    ("Hugo", "Domínguez", "CF", "20270080088", "Ruta 26 km 6, Maschwitz"),
    ("Sofía", "Acosta", "CF", "27350090099", "Rivadavia 77, Pacheco"),
    ("Albañilería", "Los Hermanos", "MT", "20290100100", "Colectora Este 2300, Benavídez"),
    ("Inmobiliaria", "Paraná SA", "RI", "30710110111", "Obra: 9 de Julio 560, Campana"),
    ("Diego", "Álvarez", "CF", "20310120122", "Sarmiento 940, Del Viso"),
    ("Lucía", "Martínez", "CF", "27330130133", "Moreno 2100, Pilar"),
    ("Electricidad", "Romero e Hijos", "MT", "20260140144", "Belgrano 300, Escobar"),
    ("Sanitarios", "Gómez Hnos", "MT", "20240150155", "Alem 1120, Tigre"),
    ("Pablo", "Sosa", "CF", "20340160166", "Las Heras 45, Ingeniero Maschwitz"),
    ("Valentina", "Ruiz", "CF", "27360170177", "Pueyrredón 890, Garín"),
    ("Estudio", "Arquitectura Cardinal", "RI", "30710180188", "Obra: Chacabuco 1500, Pilar"),
]

VEHICULOS = [("AE123CD", "Mercedes-Benz Atego 1726 volcador", 12000), ("AF456GH", "Iveco Tector con hidrogrúa", 9000),
             ("AD789JK", "Ford F-4000 playo", 4000)]
CHOFERES = [("Ramón", "Ledesma", "25111222", "Profesional E1"), ("Carlos", "Vera", "28333444", "Profesional E1"),
            ("Gustavo", "Ibáñez", "30555666", "Profesional C")]
EMPLEADOS = [("vendedor", "Marcos", "Villalba", "VENDEDOR"), ("vendedora", "Paula", "Medina", "VENDEDOR"),
             ("caja", "Laura", "Ortiz", "CAJA"), ("deposito", "Jorge", "Paz", "LOGISTICA")]

SOLICITUDES = [
    ("Martín Ríos", "11 5123-4567", "Quiero levantar una pared de 4 x 2,6 m con ladrillo hueco."),
    ("Ana Ledesma", "11 5234-5678", "Necesito presupuesto para piso de 30 m² con porcelanato."),
    ("Gabriel Soto", "11 5345-6789", "Contrapiso de 20 m² de 8 cm."),
    ("Romina Vega", "11 5456-7890", "Pintar dos habitaciones de 3x4."),
]
