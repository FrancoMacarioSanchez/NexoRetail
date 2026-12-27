"""PDF de una venta: factura A/B/C con CAE y QR, remito X o la nota de crédito que la anuló."""
import io
from decimal import Decimal

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from . import arca

NORMAL = ParagraphStyle('N', parent=getSampleStyleSheet()['Normal'], fontSize=8.5, leading=11)
NEGRITA = ParagraphStyle('B', parent=NORMAL, fontName='Helvetica-Bold')
TITULO = ParagraphStyle('T', parent=NEGRITA, fontSize=14, leading=18)
TITULO_DER = ParagraphStyle('TD', parent=TITULO, alignment=TA_RIGHT)
DERECHA = ParagraphStyle('D', parent=NORMAL, alignment=TA_RIGHT)
DERECHA_B = ParagraphStyle('DB', parent=NEGRITA, alignment=TA_RIGHT)
CENTRO = ParagraphStyle('C', parent=NORMAL, alignment=TA_CENTER)
LETRA = ParagraphStyle('L', parent=NEGRITA, fontSize=28, leading=30, alignment=TA_CENTER)
CODIGO = ParagraphStyle('Co', parent=NEGRITA, fontSize=6, leading=7, alignment=TA_CENTER)
CHICO = ParagraphStyle('Ch', parent=NORMAL, fontSize=7, leading=9)


def pesos(valor):
    return f'{Decimal(valor):,.2f}'.replace(',', '#').replace('.', ',').replace('#', '.')


def _p(texto, estilo=NORMAL):
    return Paragraph(escape(str(texto)), estilo)


def _qr(url, lado=78):
    widget = QrCodeWidget(url, barLevel='M')
    x0, y0, x1, y1 = widget.getBounds()
    dibujo = Drawing(lado, lado, transform=[lado / (x1 - x0), 0, 0, lado / (y1 - y0), 0, 0])
    dibujo.add(widget)
    return dibujo


def _encabezado(venta, empresa, nota):
    remito = venta.tipo_factura == 'X'
    if remito:
        titulo, codigo = 'Remito', 'No válido como factura'
        numero = f'{str(venta.punto_venta).zfill(4)}-{venta.pk:08d}'
        fecha = venta.fecha.date()
    else:
        titulo = 'Nota de crédito' if nota else 'Factura'
        codigo = f'Cód. {(arca.NOTA_CREDITO if nota else arca.FACTURA)[venta.tipo_factura]:02d}'
        numero = f'{str(venta.punto_venta).zfill(4)}-{(venta.nc_numero if nota else venta.numero_comprobante) or venta.pk:08d}'
        fecha = (venta.nc_fecha if nota else venta.fecha_comprobante) or venta.fecha.date()

    izquierda = [_p(getattr(empresa, 'nombre', '') or '', TITULO)]
    direccion = getattr(empresa, 'direccion', '') or ''
    if direccion and direccion != 'generic':
        izquierda.append(_p(direccion))
    if getattr(empresa, 'telefono', None):
        izquierda.append(_p(f'Tel. {empresa.telefono}'))
    if hasattr(empresa, 'get_condicion_fiscal_display') and empresa.condicion_fiscal != 'CF':
        izquierda.append(_p(empresa.get_condicion_fiscal_display()))

    derecha = [_p(titulo, TITULO_DER), _p(f'N° {numero}', DERECHA_B), _p(f'Fecha: {fecha:%d/%m/%Y}', DERECHA)]
    if getattr(empresa, 'cuit', None):
        derecha.append(_p(f'CUIT: {empresa.cuit}', DERECHA))
    if getattr(empresa, 'ingresos_brutos', ''):
        derecha.append(_p(f'Ingresos Brutos: {empresa.ingresos_brutos}', DERECHA))
    if getattr(empresa, 'inicio_actividades', None):
        derecha.append(_p(f'Inicio de actividades: {empresa.inicio_actividades:%d/%m/%Y}', DERECHA))

    letra = Table([[_p(venta.tipo_factura, LETRA)], [_p(codigo, CODIGO)]], colWidths=[56], rowHeights=[36, 18])
    letra.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 1, colors.black), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                               ('LEFTPADDING', (0, 0), (-1, -1), 1), ('RIGHTPADDING', (0, 0), (-1, -1), 1)]))
    t = Table([[izquierda, letra, derecha]], colWidths=[242, 61, 242])
    t.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'TOP'), ('LINEBELOW', (0, 0), (-1, -1), 1, colors.black),
                           ('BOTTOMPADDING', (0, 0), (-1, -1), 10)]))
    return t


def _cliente(venta, nota):
    c = venta.cliente
    filas = [_p(venta.receptor or 'Consumidor Final', NEGRITA)]
    if c and c.direcciones:
        filas.append(_p(c.direcciones))
    filas.append(_p(f"{c.get_condicion_fiscal_display() if c else 'Consumidor Final'}"
                    + (f' · CUIT/DNI {c.cuit}' if c and arca.solo_digitos(c.cuit).strip('0') else '')))
    if nota:
        filas.append(_p(f'Anula la factura {venta.tipo_factura} {venta.numero}. Motivo: {venta.motivo_anulacion}'))
    else:
        filas.append(_p(f'Condición de venta: {venta.medio_pago.nombre} · {venta.get_estado_pago_display()}'))
    t = Table([[filas]], colWidths=[545])
    t.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), 0.5, colors.grey), ('PADDING', (0, 0), (-1, -1), 6)]))
    return t


def _cuerpo(venta):
    """Renglones y totales. En B y C los precios van con el IVA incluido; en A, netos y con el IVA aparte."""
    discrimina = venta.tipo_factura == 'A'
    datos = [[_p(h, NEGRITA) for h in ('Código', 'Descripción')] + [_p(h, DERECHA_B) for h in ('Cantidad', 'Precio', 'Subtotal')]]
    for d in venta.detalles.select_related('producto'):
        factor = 1 if discrimina else 1 + Decimal(d.producto.alicuota) / 100
        datos.append([_p(d.producto.sku or d.producto_id), _p(d.producto.nombre), _p(f'{d.cantidad:.2f}'.replace('.', ','), DERECHA),
                      _p(pesos(d.precio_unitario_historico * factor), DERECHA), _p(pesos(d.subtotal * factor), DERECHA)])
    if venta.costo_envio:
        neto = Decimal(venta.costo_envio) / ((1 + arca.IVA_ENVIO / 100) if discrimina else 1)
        datos.append([_p(''), _p('Envío'), _p('1,00', DERECHA), _p(pesos(neto), DERECHA), _p(pesos(neto), DERECHA)])
    tabla = Table(datos, colWidths=[75, 240, 60, 85, 85], repeatRows=1)
    tabla.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, -1), 0.4, colors.lightgrey), ('BACKGROUND', (0, 0), (-1, 0), colors.whitesmoke),
                               ('VALIGN', (0, 0), (-1, -1), 'TOP')]))

    totales = []
    if venta.tipo_factura in ('A', 'B'):
        try:
            filas = arca.desglose_iva(venta)
        except arca.ErrorArca:
            filas = []      # venta vieja que no cierra: se muestra solo el total
        if discrimina and filas:
            totales.append(['Neto gravado', sum(f['base'] for f in filas)])
            totales += [[f"IVA {str(f['alicuota'].normalize().to_eng_string()).replace('.', ',')} %", f['importe']] for f in filas]
        elif filas:
            totales.append(['IVA contenido (Ley 27.743)', sum(f['importe'] for f in filas)])
    filas = [[_p(n, DERECHA), _p(f'$ {pesos(v)}', DERECHA)] for n, v in totales]
    filas.append([_p('TOTAL', DERECHA_B), _p(f'$ {pesos(venta.totales)}', DERECHA_B)])
    pie = Table(filas, colWidths=[170, 100], hAlign='RIGHT')
    pie.setStyle(TableStyle([('LINEABOVE', (0, -1), (-1, -1), 1, colors.black)]))
    return [tabla, Spacer(1, 10), pie]


def armar_pdf(venta, empresa, nota=False):
    partes = [_encabezado(venta, empresa, nota), Spacer(1, 8), _cliente(venta, nota), Spacer(1, 8), *_cuerpo(venta), Spacer(1, 14)]
    if venta.anulada_el and not nota:
        partes.append(_p(f'VENTA ANULADA el {venta.anulada_el:%d/%m/%Y}', TITULO))
        partes.append(Spacer(1, 8))
    cae = venta.nc_cae if nota else venta.cae
    if cae and venta.tipo_factura != 'X':
        vence = venta.nc_vencimiento_cae if nota else venta.fecha_vencimiento_cae
        texto = [_p('Comprobante autorizado', NEGRITA), _p(f'CAE N° {cae}'), _p(f'Vencimiento del CAE: {vence:%d/%m/%Y}' if vence else '')]
        t = Table([[_qr(arca.url_qr(venta, empresa, nota)), texto]], colWidths=[95, 450])
        t.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
        partes.append(t)
    elif venta.tipo_factura != 'X':
        partes.append(_p('Comprobante sin autorizar por ARCA. No válido como factura.', NEGRITA))
    if getattr(empresa, 'texto_comprobantes', '') and not nota:
        partes += [Spacer(1, 10), Paragraph(escape(empresa.texto_comprobantes).replace('\n', '<br/>'), CHICO)]
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, rightMargin=25, leftMargin=25, topMargin=25, bottomMargin=25,
                      title=f'{venta.get_tipo_factura_display()} {venta.numero}').build(partes)
    buffer.seek(0)
    return buffer
