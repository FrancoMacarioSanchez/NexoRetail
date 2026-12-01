# Previsualizador de obra (`construccion`)

Calcula los materiales de una obra a partir de sus partes y los convierte en
unidades de venta con los productos del corralón. Desde ahí se pasa directo
al POS como presupuesto.

## Cómo se usa

1. **Inventario → editar producto → 📐 Datos para obra.** Elegí el *uso en obra*
   y cargá lo que pida:

   | Uso | Qué cargar | Ejemplo |
   |---|---|---|
   | Ladrillo / bloque | largo × ancho × alto (cm) | Hueco 33 × 12 × 18 |
   | Cemento / Cal | contenido = kg por bolsa | 25 |
   | Arena / Piedra | contenido = m³ por unidad (vacío si se vende por m³) | bolsón 1 |
   | Hierro | peso = kg por barra (vacío si se vende por kg) | Ø8 × 12 m = 4,74 |
   | Cerámico | rendimiento = m² por caja (vacío si se vende por m²) | 2,03 |
   | Pegamento / Pastina | rendimiento = m² por bolsa | 5 |
   | Pintura | rendimiento = m² por lata, una mano | 200 |

2. **Menú → 📐 Previsualizador de obra.** Agregá muros, revoques, contrapisos,
   losas, pisos o pintura; cada uno se dibuja a escala y suma sus materiales.
3. **Pasar a presupuesto** abre el POS con los productos y cantidades cargados.

El borrador queda guardado en el navegador hasta que se vacíe.

## Fórmulas

* **Muro:** ladrillos/m² = 1 / ((largo + junta) × (alto + junta)) (de soga) o
  con el ancho en lugar del largo (de tizón). Mezcla = volumen del muro −
  volumen de los ladrillos.
* **Revoque / contrapiso / hormigón:** superficie × espesor = m³ de mezcla.
* Cada m³ de mezcla se descompone según **Mezclas de obra** (kg de cemento y
  cal, m³ de arena y piedra por m³). Vienen precargadas con valores de
  referencia y cada corralón las ajusta.
* Al final se suma el % de desperdicio y se redondea hacia arriba a unidades
  enteras (o a 2 decimales si el producto se vende por kg, m³ o m²).

## Código

* `calculo.py`: motor puro (sin base de datos), cubierto por `tests.py`.
* `views.py`: página, endpoint `POST /obra/calcular/` (JSON) y ABM de mezclas.
* `templates/construccion/`: pantalla con los dibujos SVG y resumen.
* El POS recibe los ítems por `sessionStorage['nexo_budget_import']`.
