"""
Informe de obra en PDF (ReportLab).

Detalla cada parte de la obra (Pared #1, Losa #1, ...) con su dibujo,
los datos cargados, las aberturas, los cálculos y los materiales, y al
final el resumen de materiales a comprar (con o sin precios).
"""

import io
from datetime import datetime

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping
import os
import reportlab

# Fuente con ², ³, ×, Ø, etc. (Bitstream Vera viene incluida con ReportLab;
# las fuentes estándar del PDF no traen todos esos símbolos)
_DIR_FUENTES = os.path.join(os.path.dirname(reportlab.__file__), 'fonts')
try:
    if 'Nx' not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont('Nx', os.path.join(_DIR_FUENTES, 'Vera.ttf')))
        pdfmetrics.registerFont(TTFont('Nx-Bold', os.path.join(_DIR_FUENTES, 'VeraBd.ttf')))
        addMapping('Nx', 0, 0, 'Nx')
        addMapping('Nx', 1, 0, 'Nx-Bold')
    FUENTE, FUENTE_B = 'Nx', 'Nx-Bold'
except Exception:  # pragma: no cover - si faltara la fuente, se usa Helvetica
    FUENTE, FUENTE_B = 'Helvetica', 'Helvetica-Bold'

# ---------------------------------------------------------------------
# Estilo
# ---------------------------------------------------------------------

INDIGO = colors.HexColor('#4f46e5')
INDIGO_SUAVE = colors.HexColor('#eef2ff')
TINTA = colors.HexColor('#0f172a')
GRIS = colors.HexColor('#64748b')
GRIS_CLARO = colors.HexColor('#e2e8f0')
FONDO = colors.HexColor('#f8fafc')
AMBAR = colors.HexColor('#b45309')

E = {
    'titulo': ParagraphStyle('titulo', fontName=FUENTE_B, fontSize=20, leading=24, textColor=TINTA),
    'sub': ParagraphStyle('sub', fontName=FUENTE, fontSize=9.5, leading=13, textColor=GRIS),
    'h2': ParagraphStyle('h2', fontName=FUENTE_B, fontSize=13, leading=16, textColor=TINTA, spaceBefore=4, spaceAfter=6),
    'h3': ParagraphStyle('h3', fontName=FUENTE_B, fontSize=9, leading=11, textColor=INDIGO, spaceBefore=6, spaceAfter=3, keepWithNext=1),
    'txt': ParagraphStyle('txt', fontName=FUENTE, fontSize=8.5, leading=11, textColor=TINTA),
    'txt_der': ParagraphStyle('txt_der', fontName=FUENTE, fontSize=8.5, leading=11, textColor=TINTA, alignment=TA_RIGHT),
    'negrita': ParagraphStyle('negrita', fontName=FUENTE_B, fontSize=8.5, leading=11, textColor=TINTA),
    'chico': ParagraphStyle('chico', fontName=FUENTE, fontSize=7.5, leading=10, textColor=GRIS),
    'aviso': ParagraphStyle('aviso', fontName=FUENTE, fontSize=8, leading=10.5, textColor=AMBAR),
}

NOMBRE_TIPO = {
    'MURO': 'Pared', 'REVOQUE': 'Revoque', 'CONTRAPISO': 'Contrapiso',
    'HORMIGON': 'Losa', 'PISO': 'Piso', 'PINTURA': 'Pintura',
}
DESCRIPCION_TIPO = {
    'MURO': 'Muro de ladrillos', 'REVOQUE': 'Revoque', 'CONTRAPISO': 'Contrapiso',
    'HORMIGON': 'Losa / platea de hormigón', 'PISO': 'Piso cerámico', 'PINTURA': 'Pintura',
}

# (clave, etiqueta, tipo de dato)
CAMPOS = {
    'MURO': [('largo', 'Largo', 'm'), ('alto', 'Alto', 'm'), ('ladrillo_id', 'Ladrillo', 'producto'),
             ('aparejo', 'Colocación', 'aparejo'), ('junta_cm', 'Junta', 'cm'),
             ('mezcla_id', 'Mezcla de asiento', 'mezcla'), ('desperdicio', 'Desperdicio', '%')],
    'REVOQUE': [('largo', 'Largo', 'm'), ('alto', 'Alto', 'm'), ('caras', 'Caras', 'caras'),
                ('grueso_cm', 'Espesor grueso', 'cm'), ('mezcla_id', 'Mezcla grueso', 'mezcla'),
                ('fino', 'Lleva fino', 'bool'), ('fino_cm', 'Espesor fino', 'cm'),
                ('mezcla_fino_id', 'Mezcla fino', 'mezcla'), ('desperdicio', 'Desperdicio', '%')],
    'CONTRAPISO': [('largo', 'Largo', 'm'), ('ancho', 'Ancho', 'm'), ('espesor_cm', 'Espesor', 'cm'),
                   ('mezcla_id', 'Mezcla', 'mezcla'), ('desperdicio', 'Desperdicio', '%')],
    'HORMIGON': [('largo', 'Largo', 'm'), ('ancho', 'Ancho', 'm'), ('espesor_cm', 'Espesor', 'cm'),
                 ('mezcla_id', 'Hormigón', 'mezcla'), ('hierro_kg_m3', 'Hierro', 'kg/m³'),
                 ('hierro_id', 'Barra de hierro', 'producto'), ('desperdicio', 'Desperdicio', '%')],
    'PISO': [('largo', 'Largo', 'm'), ('ancho', 'Ancho', 'm'), ('ceramico_id', 'Cerámico', 'producto'),
             ('adhesivo_id', 'Pegamento', 'producto'), ('pastina_id', 'Pastina', 'producto'),
             ('colocacion', 'Colocación', 'colocacion'), ('desperdicio', 'Desperdicio', '%')],
    'PINTURA': [('largo', 'Largo', 'm'), ('alto', 'Alto', 'm'), ('manos', 'Manos', 'num'),
                ('pintura_id', 'Pintura', 'producto'), ('desperdicio', 'Desperdicio', '%')],
}

METRICAS = [
    ('superficie_m2', 'Superficie neta', 'm²', 2),
    ('aberturas_m2', 'Descuento por aberturas', 'm²', 2),
    ('superficie_pintada_m2', 'Superficie pintada (todas las manos)', 'm²', 2),
    ('volumen_m3', 'Volumen', 'm³', 3),
    ('espesor_cm', 'Espesor', 'cm', 1),
    ('ladrillos_por_m2', 'Ladrillos por m²', 'un', 2),
    ('mortero_m3', 'Mezcla', 'm³', 3),
]

ABERTURAS = {'PUERTA': ('Puerta', 'P'), 'VENTANA': ('Ventana', 'V'), 'PORTON': ('Portón', 'PT'), 'VANO': ('Vano', 'H')}
UNIDADES_VENTA = {'UN': 'un', 'KG': 'kg', 'M': 'm', 'M2': 'm²', 'M3': 'm³', 'L': 'L', 'PACK': 'pack', 'BOL': 'bolsa', 'PAL': 'pallet'}


# ---------------------------------------------------------------------
# Formato
# ---------------------------------------------------------------------

def _num(v, defecto=0.0):
    try:
        return float(str(v).replace(',', '.'))
    except (TypeError, ValueError):
        return defecto


def fmt(n, dec=2):
    """Número en formato argentino, sin ceros de más: 1234.5 -> 1.234,5"""
    n = _num(n)
    texto = f'{n:,.{dec}f}'.replace(',', '§').replace('.', ',').replace('§', '.')
    if dec and ',' in texto:
        texto = texto.rstrip('0').rstrip(',')
    return texto


def pesos(n):
    return '$ ' + fmt(round(_num(n)), 0)


def _p(texto, estilo='txt'):
    return Paragraph(str(texto), E[estilo])


# ---------------------------------------------------------------------
# Dibujos (vectoriales)
# ---------------------------------------------------------------------

def _escala(ancho_m, alto_m, ancho_max, alto_max):
    if ancho_m <= 0 or alto_m <= 0:
        return 0
    return min(ancho_max / ancho_m, alto_max / alto_m)


def dibujo_pared(el, productos, ancho=250, alto=150):
    W, H = _num(el.get('largo')), _num(el.get('alto'))
    d = Drawing(ancho, alto)
    margen_izq, margen_inf = 22, 22
    s = _escala(W, H, ancho - margen_izq - 10, alto - margen_inf - 10)
    if not s:
        d.add(String(ancho / 2, alto / 2, 'Sin medidas', fontName=FUENTE, fontSize=8, fillColor=GRIS, textAnchor='middle'))
        return d
    x0, y0 = margen_izq, margen_inf
    w, h = W * s, H * s
    tipo = el.get('tipo')

    if tipo == 'MURO':
        fondo = colors.HexColor('#c2602f')
    elif tipo == 'PINTURA':
        fondo = colors.HexColor(el.get('color') or '#a5b4fc') if str(el.get('color', '')).startswith('#') else colors.HexColor('#a5b4fc')
    else:
        fondo = colors.HexColor('#ece3d3')
    d.add(Rect(x0, y0, w, h, fillColor=fondo, strokeColor=colors.HexColor('#57534e'), strokeWidth=0.6))

    # Hiladas de ladrillos (simplificadas, con traba)
    if tipo == 'MURO':
        lad = productos.get(_id(el.get('ladrillo_id'))) or {}
        junta = _num(el.get('junta_cm'), 1.5)
        hilada = (_num(lad.get('alto_cm')) + junta) / 100.0
        cara = (_num(lad.get('ancho_cm')) if el.get('aparejo') == 'tizon' else _num(lad.get('largo_cm'))) + junta
        cara /= 100.0
        mortero = colors.HexColor('#e7dfd3')
        if hilada > 0 and H / hilada <= 70:
            filas = int(H / hilada)
            for i in range(1, filas + 1):
                y = y0 + i * hilada * s
                if y < y0 + h:
                    d.add(Line(x0, y, x0 + w, y, strokeColor=mortero, strokeWidth=0.5))
            if cara > 0 and W / cara <= 60:
                for i in range(filas + 1):
                    desfase = (cara / 2) if i % 2 else 0
                    x = desfase
                    while x < W:
                        if x > 0:
                            ya, yb = y0 + i * hilada * s, min(y0 + (i + 1) * hilada * s, y0 + h)
                            d.add(Line(x0 + x * s, ya, x0 + x * s, yb, strokeColor=mortero, strokeWidth=0.5))
                        x += cara

    # Aberturas
    contadores = {}
    for a in el.get('aberturas') or []:
        if not isinstance(a, dict):
            continue
        t = str(a.get('tipo') or 'VANO').upper()
        nombre, sigla = ABERTURAS.get(t, ABERTURAS['VANO'])
        contadores[sigla] = contadores.get(sigla, 0) + 1
        ax, ay = _num(a.get('x')), _num(a.get('y'))
        aw, ah = min(_num(a.get('ancho')), max(W - ax, 0)), min(_num(a.get('alto')), max(H - ay, 0))
        if aw <= 0 or ah <= 0:
            continue
        relleno = {'PUERTA': '#b45309', 'VENTANA': '#bfdbfe', 'PORTON': '#94a3b8'}.get(t, '#ffffff')
        if tipo == 'MURO':
            d.add(Rect(x0 + (ax - 0.1) * s, y0 + (ay + ah) * s, (aw + 0.2) * s, 0.12 * s,
                       fillColor=colors.HexColor('#9ca3af'), strokeColor=None))
        d.add(Rect(x0 + ax * s, y0 + ay * s, aw * s, ah * s, fillColor=colors.HexColor(relleno),
                   strokeColor=colors.HexColor('#334155'), strokeWidth=0.7))
        if t == 'VENTANA':
            d.add(Line(x0 + (ax + aw / 2) * s, y0 + ay * s, x0 + (ax + aw / 2) * s, y0 + (ay + ah) * s,
                       strokeColor=colors.white, strokeWidth=0.8))
        d.add(String(x0 + (ax + aw / 2) * s, y0 + (ay + ah / 2) * s - 3, f'{sigla}{contadores[sigla]}',
                     fontName=FUENTE_B, fontSize=7, fillColor=TINTA, textAnchor='middle'))

    # Piso y cotas
    d.add(Line(x0 - 6, y0, x0 + w + 6, y0, strokeColor=colors.HexColor('#78716c'), strokeWidth=1.4))
    d.add(String(x0 + w / 2, 6, f'{fmt(W)} m', fontName=FUENTE_B, fontSize=7.5, fillColor=GRIS, textAnchor='middle'))
    alto_txt = String(0, 0, f'{fmt(H)} m', fontName=FUENTE_B, fontSize=7.5, fillColor=GRIS, textAnchor='middle')
    alto_txt.x, alto_txt.y = 9, y0 + h / 2
    d.add(alto_txt)
    return d


def dibujo_losa(el, ancho=250, alto=150):
    L, A = _num(el.get('largo')), _num(el.get('ancho'))
    d = Drawing(ancho, alto)
    if L <= 0 or A <= 0:
        d.add(String(ancho / 2, alto / 2, 'Sin medidas', fontName=FUENTE, fontSize=8, fillColor=GRIS, textAnchor='middle'))
        return d
    E_vis = max(_num(el.get('espesor_cm')) / 100.0, max(L, A) * 0.06)
    import math
    c, sn = math.cos(math.pi / 6), math.sin(math.pi / 6)

    def P(x, y, z):
        return ((x - y) * c, -(x + y) * sn + z)

    pts_top = [P(0, 0, E_vis), P(L, 0, E_vis), P(L, A, E_vis), P(0, A, E_vis)]
    pts_der = [P(L, 0, E_vis), P(L, A, E_vis), P(L, A, 0), P(L, 0, 0)]
    pts_fre = [P(0, A, E_vis), P(L, A, E_vis), P(L, A, 0), P(0, A, 0)]
    todos = pts_top + pts_der + pts_fre
    minx, maxx = min(p[0] for p in todos), max(p[0] for p in todos)
    miny, maxy = min(p[1] for p in todos), max(p[1] for p in todos)
    s = _escala(maxx - minx, maxy - miny, ancho - 30, alto - 30)
    ox, oy = 15 - minx * s, 18 - miny * s

    def poly(pts, color):
        plano = []
        for x, y in pts:
            plano += [ox + x * s, oy + y * s]
        return Polygon(plano, fillColor=colors.HexColor(color), strokeColor=colors.HexColor('#475569'), strokeWidth=0.5)

    tonos = ['#d5dbe3', '#a8b2bf', '#7d8897'] if el.get('tipo') == 'HORMIGON' else ['#d9c9a6', '#bba67f', '#937f5b']
    d.add(poly(pts_fre, tonos[1]))
    d.add(poly(pts_der, tonos[2]))
    d.add(poly(pts_top, tonos[0]))
    if el.get('tipo') == 'HORMIGON' and _num(el.get('hierro_kg_m3')) > 0:
        paso = max(L, A) / 10
        x = paso
        while x < L:
            a, b = P(x, 0, E_vis), P(x, A, E_vis)
            d.add(Line(ox + a[0] * s, oy + a[1] * s, ox + b[0] * s, oy + b[1] * s, strokeColor=colors.HexColor('#334155'), strokeWidth=0.4))
            x += paso
        y = paso
        while y < A:
            a, b = P(0, y, E_vis), P(L, y, E_vis)
            d.add(Line(ox + a[0] * s, oy + a[1] * s, ox + b[0] * s, oy + b[1] * s, strokeColor=colors.HexColor('#334155'), strokeWidth=0.4))
            y += paso
    mL, mA = P(L / 2, A, 0), P(L, A / 2, 0)
    d.add(String(ox + mL[0] * s - 8, oy + mL[1] * s - 12, f'{fmt(L)} m', fontName=FUENTE_B, fontSize=7.5, fillColor=GRIS, textAnchor='middle'))
    d.add(String(ox + mA[0] * s + 8, oy + mA[1] * s - 10, f'{fmt(A)} m', fontName=FUENTE_B, fontSize=7.5, fillColor=GRIS))
    d.add(String(ancho - 4, alto - 10, f'e = {fmt(el.get("espesor_cm"), 1)} cm', fontName=FUENTE_B, fontSize=7.5, fillColor=INDIGO, textAnchor='end'))
    return d


def dibujo_piso(el, productos, ancho=250, alto=150):
    W, H = _num(el.get('largo')), _num(el.get('ancho'))
    d = Drawing(ancho, alto)
    s = _escala(W, H, ancho - 30, alto - 30)
    if not s:
        d.add(String(ancho / 2, alto / 2, 'Sin medidas', fontName=FUENTE, fontSize=8, fillColor=GRIS, textAnchor='middle'))
        return d
    x0, y0, w, h = 22, 20, W * s, H * s
    d.add(Rect(x0, y0, w, h, fillColor=colors.HexColor('#f1f5f9'), strokeColor=colors.HexColor('#64748b'), strokeWidth=0.6))
    cer = productos.get(_id(el.get('ceramico_id'))) or {}
    tw = (_num(cer.get('largo_cm')) or 45) / 100.0
    th = (_num(cer.get('ancho_cm')) or tw * 100) / 100.0
    if W / tw <= 60 and H / th <= 60:
        trabada = el.get('colocacion') == 'trabada'
        fila, y = 0, 0.0
        while y < H:
            d.add(Line(x0, y0 + y * s, x0 + w, y0 + y * s, strokeColor=colors.HexColor('#cbd5e1'), strokeWidth=0.4))
            x = (tw / 2) if (trabada and fila % 2) else tw
            while x < W:
                d.add(Line(x0 + x * s, y0 + y * s, x0 + x * s, y0 + min(y + th, H) * s, strokeColor=colors.HexColor('#cbd5e1'), strokeWidth=0.4))
                x += tw
            y += th
            fila += 1
    d.add(String(x0 + w / 2, 6, f'{fmt(W)} m', fontName=FUENTE_B, fontSize=7.5, fillColor=GRIS, textAnchor='middle'))
    d.add(String(10, y0 + h / 2, f'{fmt(H)} m', fontName=FUENTE_B, fontSize=7.5, fillColor=GRIS, textAnchor='middle'))
    return d


def _id(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------
# Tablas
# ---------------------------------------------------------------------

def _tabla(filas, anchos, encabezado=True, alinear_der=()):
    t = Table(filas, colWidths=anchos, repeatRows=1 if encabezado else 0)
    estilo = [
        ('FONTNAME', (0, 0), (-1, -1), FUENTE),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('TEXTCOLOR', (0, 0), (-1, -1), TINTA),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('LINEBELOW', (0, 0), (-1, -1), 0.4, GRIS_CLARO),
    ]
    if encabezado:
        estilo += [
            ('FONTNAME', (0, 0), (-1, 0), FUENTE_B),
            ('FONTSIZE', (0, 0), (-1, 0), 7),
            ('TEXTCOLOR', (0, 0), (-1, 0), GRIS),
            ('BACKGROUND', (0, 0), (-1, 0), FONDO),
        ]
    for col in alinear_der:
        estilo.append(('ALIGN', (col, 0), (col, -1), 'RIGHT'))
    t.setStyle(TableStyle(estilo))
    return t


def _valor_campo(el, clave, tipo, productos, mezclas):
    v = el.get(clave)
    if tipo == 'producto':
        p = productos.get(_id(v))
        return p['nombre'] if p else '-'
    if tipo == 'mezcla':
        m = mezclas.get(_id(v))
        if m:
            return m['nombre']
        return '-'
    if tipo == 'aparejo':
        return 'De tizón (muro doble)' if v == 'tizon' else 'De soga (muro simple)'
    if tipo == 'caras':
        return '2 caras' if str(v) == '2' else '1 cara'
    if tipo == 'bool':
        return 'Sí' if v not in (False, 'false', '0', 0, None, '') else 'No'
    if tipo == 'colocacion':
        return 'Trabada' if v == 'trabada' else 'Recta'
    if tipo == 'num':
        return fmt(v, 0)
    return f'{fmt(v)} {tipo}'


# ---------------------------------------------------------------------
# Documento
# ---------------------------------------------------------------------

def generar_informe(proyecto, resultado, productos, mezclas, *, comercio='', titulo='Informe de obra',
                    cliente='', referencia='', con_precios=True):
    """Devuelve los bytes del PDF."""
    buffer = io.BytesIO()
    ancho_util = A4[0] - 30 * mm

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(INDIGO)
        canvas.rect(0, A4[1] - 6, A4[0], 6, fill=1, stroke=0)
        canvas.setFont(FUENTE, 7.5)
        canvas.setFillColor(GRIS)
        canvas.drawString(15 * mm, 10 * mm, f'{comercio} · {titulo}' if comercio else titulo)
        canvas.drawRightString(A4[0] - 15 * mm, 10 * mm, f'Página {doc.page}')
        canvas.restoreState()

    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title=titulo, author=comercio or 'NexoRetail')
    h = []

    # ---------------- Encabezado ----------------
    elementos_in = [e for e in (proyecto.get('elementos') or []) if isinstance(e, dict)]
    elementos_res = {r.get('id'): r for r in resultado.get('elementos', [])}
    superficie = sum(_num((r.get('metricas') or {}).get('superficie_m2')) for r in resultado.get('elementos', []))

    datos = [f'Fecha: <b>{datetime.now():%d/%m/%Y %H:%M}</b>']
    if referencia:
        datos.append(f'Referencia: <b>{referencia}</b>')
    if cliente:
        datos.append(f'Cliente: <b>{cliente}</b>')
    h.append(_p(comercio or 'NexoRetail', 'sub'))
    h.append(_p(titulo, 'titulo'))
    h.append(Spacer(1, 4))
    h.append(_p(' · '.join(datos), 'sub'))
    h.append(Spacer(1, 10))

    resumen = [
        [_p('PARTES DE LA OBRA', 'chico'), _p('SUPERFICIE TOTAL', 'chico'), _p('MATERIALES', 'chico')]
        + ([_p('TOTAL CON IVA', 'chico')] if con_precios else []),
        [_p(f'<b>{len(elementos_in)}</b>', 'h2'), _p(f'<b>{fmt(superficie)} m²</b>', 'h2'),
         _p(f'<b>{len(resultado.get("materiales", []))}</b>', 'h2')]
        + ([_p(f'<b>{pesos((resultado.get("totales") or {}).get("total"))}</b>', 'h2')] if con_precios else []),
    ]
    cols = 4 if con_precios else 3
    t = Table(resumen, colWidths=[ancho_util / cols] * cols)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), INDIGO_SUAVE),
        ('LEFTPADDING', (0, 0), (-1, -1), 10), ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, -1), (-1, -1), 6),
        ('LINEAFTER', (0, 0), (-2, -1), 0.6, colors.white),
    ]))
    h.append(t)
    h.append(Spacer(1, 14))

    # ---------------- Cada parte de la obra ----------------
    numeracion = {}
    for el in elementos_in:
        tipo = str(el.get('tipo') or '').upper()
        if tipo not in CAMPOS:
            continue
        numeracion[tipo] = numeracion.get(tipo, 0) + 1
        etiqueta = f'{NOMBRE_TIPO[tipo]} #{numeracion[tipo]}'
        nombre = (el.get('nombre') or '').strip()
        sub = DESCRIPCION_TIPO[tipo] + (f' · {nombre}' if nombre and nombre != DESCRIPCION_TIPO[tipo] else '')
        r = elementos_res.get(el.get('id')) or {}

        bloque = []
        cab = Table([[_p(f'<font color="#ffffff"><b>{etiqueta}</b></font>', 'txt'),
                      _p(f'<font color="#e0e7ff">{sub}</font>', 'txt')]],
                    colWidths=[30 * mm, ancho_util - 30 * mm])
        cab.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, -1), INDIGO),
                                 ('TOPPADDING', (0, 0), (-1, -1), 5), ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                                 ('LEFTPADDING', (0, 0), (-1, -1), 8)]))
        bloque.append(cab)
        bloque.append(Spacer(1, 6))

        if tipo in ('MURO', 'REVOQUE', 'PINTURA'):
            dib = dibujo_pared(el, productos)
        elif tipo == 'PISO':
            dib = dibujo_piso(el, productos)
        else:
            dib = dibujo_losa(el)

        filas_datos = [[_p('DATOS CARGADOS', 'chico'), '']]
        for clave, etiqueta_campo, t_campo in CAMPOS[tipo]:
            if tipo == 'REVOQUE' and clave in ('fino_cm', 'mezcla_fino_id') and \
                    el.get('fino') in (False, 'false', '0', 0):
                continue
            if tipo == 'HORMIGON' and clave == 'hierro_id' and _num(el.get('hierro_kg_m3')) <= 0:
                continue
            filas_datos.append([_p(etiqueta_campo, 'chico'), _p(_valor_campo(el, clave, t_campo, productos, mezclas))])
        m = r.get('metricas') or {}
        idx_res = len(filas_datos)
        filas_datos.append([_p('RESULTADOS', 'chico'), ''])
        for clave, etiqueta_m, unidad, dec in METRICAS:
            if m.get(clave):
                filas_datos.append([_p(etiqueta_m, 'chico'), _p(f'<b>{fmt(m[clave], dec)} {unidad}</b>')])
        tabla_datos = _tabla(filas_datos, [32 * mm, ancho_util - 250 - 32 * mm - 8], encabezado=False)
        tabla_datos.setStyle(TableStyle([('SPAN', (0, 0), (-1, 0)),
                                         ('SPAN', (0, idx_res), (-1, idx_res)),
                                         ('TOPPADDING', (0, idx_res), (-1, idx_res), 8),
                                         ('LINEBELOW', (0, 0), (-1, -1), 0.3, GRIS_CLARO)]))
        fila = Table([[dib, tabla_datos]], colWidths=[250 + 8, ancho_util - 250 - 8])
        fila.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LEFTPADDING', (0, 0), (-1, -1), 0),
                                  ('BACKGROUND', (0, 0), (0, 0), FONDO)]))
        bloque.append(fila)
        bloque = [KeepTogether(bloque)]

        # Aberturas
        aberturas = [a for a in (el.get('aberturas') or []) if isinstance(a, dict)]
        if tipo in ('MURO', 'REVOQUE', 'PINTURA') and aberturas:
            bloque.append(_p('ABERTURAS', 'h3'))
            filas = [['Ref.', 'Tipo', 'Ancho', 'Alto', 'Desde izq.', 'Desde piso', 'Superficie']]
            cont = {}
            for a in aberturas:
                nombre_ab, sigla = ABERTURAS.get(str(a.get('tipo') or 'VANO').upper(), ABERTURAS['VANO'])
                cont[sigla] = cont.get(sigla, 0) + 1
                filas.append([f'{sigla}{cont[sigla]}', nombre_ab, f'{fmt(a.get("ancho"))} m', f'{fmt(a.get("alto"))} m',
                              f'{fmt(a.get("x"))} m', f'{fmt(a.get("y"))} m',
                              f'{fmt(_num(a.get("ancho")) * _num(a.get("alto")))} m²'])
            bloque.append(_tabla(filas, [14 * mm, 26 * mm] + [(ancho_util - 40 * mm) / 5] * 5, alinear_der=(2, 3, 4, 5, 6)))

        # Materiales de esta parte
        mats = r.get('materiales') or []
        bloque.append(_p('MATERIALES DE ESTA PARTE', 'h3'))
        if mats:
            filas = [['Material', 'Cantidad']]
            for x in mats:
                dec = 0 if x.get('unidad') == 'un' else 2
                filas.append([_p(x.get('detalle', '')), f'{fmt(x.get("cantidad"), dec)} {x.get("unidad", "")}'])
            bloque.append(_tabla(filas, [ancho_util - 40 * mm, 40 * mm], alinear_der=(1,)))
        else:
            bloque.append(_p('Sin materiales calculados.', 'chico'))
        for adv in r.get('advertencias') or []:
            bloque.append(_p(f'Atención: {adv}', 'aviso'))
        bloque.append(Spacer(1, 16))
        h.extend(bloque)

    # ---------------- Resumen de compra ----------------
    h.append(_p('Materiales a comprar', 'h2'))
    materiales = resultado.get('materiales') or []
    if con_precios:
        filas = [['Producto', 'Uso', 'Necesario', 'A comprar', 'Precio unit.', 'Subtotal c/IVA']]
        anchos = [ancho_util - 128 * mm, 24 * mm, 24 * mm, 24 * mm, 26 * mm, 30 * mm]
    else:
        filas = [['Producto', 'Uso', 'Necesario', 'A comprar']]
        anchos = [ancho_util - 78 * mm, 26 * mm, 26 * mm, 26 * mm]
    for x in materiales:
        dec = 0 if x.get('unidad_base') == 'un' else 2
        necesario = f'{fmt(x.get("cantidad_necesaria"), dec)} {x.get("unidad_base", "")}'
        if x.get('unidades') is None:
            a_comprar = '-'
        else:
            unidad = UNIDADES_VENTA.get(x.get("unidad_venta"), "")
            if unidad in ('bolsa', 'pallet', 'pack') and _num(x.get('unidades')) != 1:
                unidad += 's'
            a_comprar = f'{fmt(x.get("unidades"), 2 if x.get("fraccionable") else 0)} {unidad}'
        fila = [_p(x.get('nombre', '')), _p(x.get('rol_nombre', ''), 'chico'), necesario, _p(f'<b>{a_comprar}</b>', 'txt_der')]
        if con_precios:
            fila += [pesos(x.get('precio')), _p(f'<b>{pesos(x.get("subtotal_con_iva"))}</b>', 'txt_der')]
        filas.append(fila)
    if not materiales:
        filas.append(['Sin materiales'] + [''] * (len(filas[0]) - 1))
    h.append(_tabla(filas, anchos, alinear_der=tuple(range(2, len(filas[0])))))

    if con_precios:
        tot = resultado.get('totales') or {}
        h.append(Spacer(1, 6))
        totales = Table([
            ['Neto', pesos(tot.get('neto'))],
            ['IVA', pesos(tot.get('iva'))],
            ['TOTAL', pesos(tot.get('total'))],
        ], colWidths=[30 * mm, 35 * mm], hAlign='RIGHT')
        totales.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), FUENTE), ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('TEXTCOLOR', (0, 0), (-1, 1), GRIS), ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('FONTNAME', (0, 2), (-1, 2), FUENTE_B), ('FONTSIZE', (0, 2), (-1, 2), 11),
            ('TEXTCOLOR', (0, 2), (-1, 2), colors.white), ('BACKGROUND', (0, 2), (-1, 2), INDIGO),
            ('TOPPADDING', (0, 2), (-1, 2), 5), ('BOTTOMPADDING', (0, 2), (-1, 2), 5),
        ]))
        h.append(totales)

    for adv in resultado.get('advertencias') or []:
        h.append(_p(f'Atención: {adv}', 'aviso'))

    h.append(Spacer(1, 14))
    h.append(_p('Las cantidades son estimativas: se calculan con las medidas cargadas, las dosificaciones de mezcla '
                'configuradas y el porcentaje de desperdicio indicado en cada parte. Conviene validarlas con el '
                'profesional a cargo de la obra.' + ('' if con_precios else ' Los precios se informan por separado en el presupuesto.'),
                'chico'))

    doc.build(h, onFirstPage=pie, onLaterPages=pie)
    return buffer.getvalue()
