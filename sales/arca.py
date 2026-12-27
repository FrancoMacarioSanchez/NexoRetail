"""
Factura electrónica: pide el CAE a APIServiceARCA, el servicio de CoreX que habla con ARCA.

Cada pedido lleva una `referencia` fija por venta: si la respuesta se pierde, se puede reintentar sin
que la factura salga dos veces.
"""
import base64
import json
import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

import requests
from django.conf import settings
from django.db import connection

CENTAVO = Decimal('0.01')
TOLERANCIA = Decimal('0.05')      # redondeo por renglón
IVA_ENVIO = Decimal('21.00')      # el envío se cobra con el IVA incluido (a confirmar con el contador)
ID_ALICUOTA = {Decimal('0.00'): 3, Decimal('10.50'): 4, Decimal('21.00'): 5, Decimal('27.00'): 6}
FACTURA = {'A': 1, 'B': 6, 'C': 11}
NOTA_CREDITO = {'A': 3, 'B': 8, 'C': 13}
CONDICION_RECEPTOR = {'RI': 1, 'EX': 4, 'CF': 5, 'MT': 6}


class ErrorArca(Exception):
    """incierto=True: no se sabe si ARCA emitió. Hay que reintentar con la misma referencia, nunca con otra."""
    def __init__(self, mensaje, incierto=False):
        super().__init__(mensaje)
        self.incierto = incierto


def solo_digitos(valor):
    return re.sub(r'\D', '', str(valor or ''))


def clave_servicio(empresa):
    return settings.ARCA_API_KEY or getattr(empresa, 'api_key_arca', None) or ''


def letras_posibles(empresa, cliente):
    """Qué factura corresponde según quién vende y quién compra. Vacío si falta la condición del que vende."""
    emisor = getattr(empresa, 'condicion_fiscal', None)
    if emisor in ('MT', 'EX'):
        return ['C']
    if emisor == 'RI':
        return ['A'] if cliente and cliente.condicion_fiscal in ('RI', 'MT') else ['B']
    return []


def problema_para_facturar(empresa, cliente, letra):
    """Mensaje para mostrar si no se puede facturar, o '' si está todo listo."""
    if len(solo_digitos(getattr(empresa, 'cuit', ''))) != 11:
        return 'Falta el CUIT de tu empresa. Cargalo en Configuración → Mi empresa.'
    posibles = letras_posibles(empresa, cliente)
    if not posibles:
        return 'Falta la condición fiscal de tu empresa. Cargala en Configuración → Mi empresa.'
    if not solo_digitos(getattr(empresa, 'punto_venta', '')):
        return 'Falta el punto de venta de tu empresa. Cargalo en Configuración → Mi empresa.'
    if not getattr(empresa, 'delegacion_aprobada', False):
        return 'Todavía no está activada la factura electrónica de tu empresa. Podés registrar la venta como Remito (X).'
    if not clave_servicio(empresa):
        return 'La factura electrónica no está configurada en el sistema. Escribinos a soporte@corexit.tech.'
    if letra not in posibles:
        quien = cliente.get_condicion_fiscal_display() if cliente else 'Consumidor Final'
        return f'A este cliente ({quien}) le corresponde Factura {posibles[0]}, no {letra}.'
    if letra == 'A' and len(solo_digitos(cliente.cuit)) != 11:
        return 'Para hacer Factura A el cliente necesita un CUIT de 11 dígitos. Corregilo en su ficha.'
    return ''


def desglose_iva(venta):
    """[{id, base, importe}] por alícuota. La suma da exactamente el total de la venta."""
    bases = {}
    for d in venta.detalles.select_related('producto'):
        alicuota = Decimal(d.producto.alicuota).quantize(CENTAVO)
        bases[alicuota] = bases.get(alicuota, Decimal('0')) + d.subtotal
    if venta.costo_envio:
        neto = Decimal(venta.costo_envio) / (1 + IVA_ENVIO / 100)
        bases[IVA_ENVIO] = bases.get(IVA_ENVIO, Decimal('0')) + neto
    filas = []
    for alicuota, base in sorted(bases.items()):
        if alicuota not in ID_ALICUOTA:
            raise ErrorArca(f'ARCA no tiene una alícuota de {alicuota} %. Revisá los productos.')
        filas.append({'id': ID_ALICUOTA[alicuota], 'alicuota': alicuota, 'base': base.quantize(CENTAVO, ROUND_HALF_UP),
                      'importe': (base * alicuota / 100).quantize(CENTAVO, ROUND_HALF_UP)})
    if not filas:
        raise ErrorArca('La venta no tiene productos.')
    diferencia = Decimal(venta.totales) - sum(f['base'] + f['importe'] for f in filas)
    if abs(diferencia) > TOLERANCIA:
        raise ErrorArca('El total de la venta no coincide con sus productos: cambió el IVA de un producto después '
                        'de presupuestar. Actualizá el presupuesto y volvé a vender.')
    mayor = max(filas, key=lambda f: f['base'])
    mayor['base'] += diferencia
    return filas


def _receptor(cliente):
    numero = solo_digitos(cliente.cuit) if cliente else ''
    condicion = CONDICION_RECEPTOR.get(cliente.condicion_fiscal, 5) if cliente else 5
    if len(numero) == 11:
        return {'cliente_doc_tipo': 80, 'cliente_doc_nro': int(numero), 'cliente_condicion_iva': condicion}
    if len(numero) in (7, 8) and int(numero):
        return {'cliente_doc_tipo': 96, 'cliente_doc_nro': int(numero), 'cliente_condicion_iva': condicion}
    return {'cliente_doc_tipo': 99, 'cliente_doc_nro': 0, 'cliente_condicion_iva': 5}


def _fecha(valor):
    valor = solo_digitos(valor)[:8]
    return datetime.strptime(valor, '%Y%m%d').date() if len(valor) == 8 else None


def _pedir(empresa, venta, tipo, referencia, asociado=None):
    pedido = {
        'saas': 'NexoRetail',
        'tenant': connection.schema_name,
        'cuit_emisor': solo_digitos(empresa.cuit),
        'punto_venta': int(solo_digitos(venta.punto_venta)),
        'monto_total': str(venta.totales),
        'tipo_comprobante': tipo,
        'concepto': 1,
        'referencia': referencia,
        **_receptor(venta.cliente),
    }
    if venta.tipo_factura in ('A', 'B'):
        pedido['iva'] = [{'id': f['id'], 'base': str(f['base']), 'importe': str(f['importe'])} for f in desglose_iva(venta)]
    if asociado:
        pedido['asociado'] = asociado
    try:
        r = requests.post(settings.ARCA_API_URL, json=pedido, headers={'X-Api-Key': clave_servicio(empresa)}, timeout=60)
    except requests.ConnectionError as e:
        raise ErrorArca('No pudimos conectarnos con el servicio de facturación. Probá de nuevo en unos minutos.', incierto=True) from e
    except requests.RequestException as e:
        raise ErrorArca('El servicio de facturación no respondió a tiempo. Reintentá: no se va a duplicar.', incierto=True) from e
    try:
        datos = r.json()
    except ValueError:
        datos = {}
    if r.status_code in (200, 201) and datos.get('status') == 'ok' and datos.get('cae'):
        return {'cae': datos['cae'], 'numero': datos.get('numero'), 'vencimiento': _fecha(datos.get('vencimiento_cae')),
                'fecha': _fecha(datos.get('fecha_comprobante'))}
    if r.status_code in (409, 502, 503, 504) or r.status_code >= 500:
        raise ErrorArca('ARCA no respondió. Reintentá en unos minutos: no se va a duplicar.', incierto=True)
    if r.status_code in (401, 403):
        raise ErrorArca('El servicio de facturación no reconoce a Nexo Retail. Escribinos a soporte@corexit.tech.')
    raise ErrorArca(f'ARCA rechazó el comprobante: {_motivo(datos)}')


def _motivo(datos):
    detalle = datos.get('detalle', datos) if isinstance(datos, dict) else datos
    errores = detalle.get('errores') if isinstance(detalle, dict) else None
    texto = errores or detalle
    if isinstance(texto, list):
        texto = '; '.join(str(e.get('mensaje') or e.get('msg') or e.get('Msg') or e) if isinstance(e, dict) else str(e) for e in texto)
    elif isinstance(texto, dict):
        texto = '; '.join(f'{" ".join(map(str, v)) if isinstance(v, list) else v}' for v in texto.values())
    return str(texto or 'sin detalle')[:400]


def emitir_factura(venta, empresa):
    """Pide el CAE de una venta A, B o C y lo guarda. Lanza ErrorArca (y deja el motivo en la venta)."""
    if venta.cae:
        return venta
    # Queda marcada antes de salir: si el proceso se corta, después se sabe que hay que reintentar
    venta.arca_incierto = True
    venta.save(update_fields=['arca_incierto'])
    try:
        r = _pedir(empresa, venta, FACTURA[venta.tipo_factura], f'venta-{venta.pk}')
    except ErrorArca as e:
        venta.error_arca, venta.arca_incierto = str(e), e.incierto
        venta.save(update_fields=['error_arca', 'arca_incierto'])
        raise
    venta.cae, venta.fecha_vencimiento_cae = r['cae'], r['vencimiento']
    venta.numero_comprobante, venta.fecha_comprobante, venta.error_arca = r['numero'], r['fecha'], ''
    venta.arca_incierto = False
    venta.save(update_fields=['cae', 'fecha_vencimiento_cae', 'numero_comprobante', 'fecha_comprobante', 'error_arca',
                              'arca_incierto'])
    return venta


def emitir_nota_credito(venta, empresa):
    """Nota de crédito por el total de una factura con CAE. Devuelve {cae, numero, vencimiento, fecha}."""
    if not venta.numero_comprobante:
        raise ErrorArca('Esta factura no tiene guardado su número de ARCA. Escribinos a soporte@corexit.tech para anularla.')
    asociado = {'tipo': FACTURA[venta.tipo_factura], 'punto_venta': int(solo_digitos(venta.punto_venta)),
                'numero': venta.numero_comprobante}
    if venta.fecha_comprobante:
        asociado['fecha'] = venta.fecha_comprobante.isoformat()
    return _pedir(empresa, venta, NOTA_CREDITO[venta.tipo_factura], f'nc-venta-{venta.pk}', asociado)


def url_qr(venta, empresa, nota=False):
    """Dirección del QR obligatorio de los comprobantes electrónicos (RG 4892)."""
    receptor = _receptor(venta.cliente)
    fecha = (venta.nc_fecha if nota else venta.fecha_comprobante) or venta.fecha.date()
    datos = {
        'ver': 1, 'fecha': fecha.isoformat(), 'cuit': int(solo_digitos(empresa.cuit) or 0),
        'ptoVta': int(solo_digitos(venta.punto_venta) or 0),
        'tipoCmp': (NOTA_CREDITO if nota else FACTURA)[venta.tipo_factura],
        'nroCmp': (venta.nc_numero if nota else venta.numero_comprobante) or 0,
        'importe': float(venta.totales), 'moneda': 'PES', 'ctz': 1,
        'tipoDocRec': receptor['cliente_doc_tipo'], 'nroDocRec': receptor['cliente_doc_nro'],
        'tipoCodAut': 'E', 'codAut': int(solo_digitos(venta.nc_cae if nota else venta.cae) or 0),
    }
    return 'https://www.afip.gob.ar/fe/qr/?p=' + base64.b64encode(json.dumps(datos, separators=(',', ':')).encode()).decode()
