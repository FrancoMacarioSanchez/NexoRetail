"""
Ganchos de Nexo Retail para el agente de CoreX (corex_agent).

El Hub de CoreX llama a /corex/v1/ (en el dominio público) para crear,
suspender y medir corralones. Acá se adapta ese contrato a los modelos
de Nexo Retail. Configuración en settings.py (COREX_*).
"""
import re
from datetime import datetime, time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db.models import Count, Sum
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django_tenants.utils import schema_context

MEDIOS_DE_PAGO_INICIALES = [
    # (nombre, permite comprobante interno)
    ('Efectivo', True),
    ('Transferencia', True),
    ('Mercado Pago', False),
    ('Tarjeta de débito', False),
    ('Tarjeta de crédito', False),
]

CONDICIONES = {
    'responsable_inscripto': 'RI', 'ri': 'RI',
    'monotributo': 'MT', 'monotributista': 'MT', 'mt': 'MT',
    'exento': 'EX', 'ex': 'EX',
    'consumidor_final': 'CF', 'cf': 'CF',
}


def _dominio_base():
    return getattr(settings, 'NEXO_TENANT_DOMAIN_BASE', 'corexit.tech')


def _prefijo():
    return getattr(settings, 'NEXO_TENANT_PREFIX', 'rtl')


def dominio_para(schema_name):
    """rtl<identificador>.corexit.tech — el formato que atiende Nginx."""
    sub = schema_name.replace('_', '-')
    if not sub.startswith(_prefijo()):
        sub = f'{_prefijo()}{sub}'
    return f'{sub}.{_dominio_base()}'


def _solo_digitos(valor, largo):
    return re.sub(r'\D', '', str(valor or ''))[:largo] or None


# ---------------------------------------------------------------------
# Alta del corralón (COREX_TENANT_FACTORY)
# ---------------------------------------------------------------------

def crear_tenant(datos):
    from .models import Client, Domain

    schema = datos['schema_name']
    cliente = datos.get('cliente') or {}
    cuit = _solo_digitos(cliente.get('cuit'), 11)
    if cuit and Client.objects.filter(cuit=cuit).exclude(schema_name='public').exists():
        raise ValueError(f'Ya existe un corralón con el CUIT {cuit}.')

    dominio = dominio_para(schema)
    if Domain.objects.filter(domain=dominio).exists():
        raise ValueError(f'El dominio {dominio} ya está en uso.')

    condicion = CONDICIONES.get(str(cliente.get('condicion_fiscal') or '').lower(), 'CF')
    tenant = Client(
        schema_name=schema,
        nombre=(datos.get('nombre') or cliente.get('empresa') or cliente.get('nombre') or schema)[:100],
        cuit=cuit,
        email=cliente.get('email') or (datos.get('admin') or {}).get('email') or None,
        direccion=(cliente.get('domicilio') or '')[:255] or 'generic',
        condicion_fiscal=condicion,
        activo=True,
    )
    tenant.save()  # auto_create_schema: crea el schema y corre las migraciones (mezclas incluidas)
    Domain.objects.create(domain=dominio, tenant=tenant, is_primary=True)

    # Datos mínimos para poder vender desde el primer día
    with schema_context(schema):
        from sales.models import MedioPago
        for nombre, interno in MEDIOS_DE_PAGO_INICIALES:
            MedioPago.objects.get_or_create(nombre=nombre, defaults={'permite_comprobante_interno': interno})
    return tenant


# ---------------------------------------------------------------------
# Administrador del corralón (COREX_ADMIN_FACTORY)
# ---------------------------------------------------------------------

def crear_admin(tenant, admin):
    """
    Crea el administrador SIN contraseña y le manda (o devuelve) un link de un
    solo uso para que la defina. Nunca viaja una contraseña al Hub.
    """
    if not admin or not admin.get('username'):
        return {}
    from .models import Domain

    User = get_user_model()
    dominio = Domain.objects.filter(tenant=tenant, is_primary=True).values_list('domain', flat=True).first()
    with schema_context(tenant.schema_name):
        usuario, creado = User.objects.get_or_create(username=admin['username'][:150], defaults={
            'email': admin.get('email', ''), 'first_name': (admin.get('nombre') or '')[:150],
            'is_staff': True, 'is_superuser': True,
        })
        if creado:
            usuario.set_unusable_password()
            usuario.save()
        uid = urlsafe_base64_encode(force_bytes(usuario.pk))
        token = default_token_generator.make_token(usuario)
    link = f'https://{dominio}/cuenta/definir/{uid}/{token}/' if dominio else ''

    extra = {'link_invitacion': link} if link else {}
    if link and usuario.email and getattr(settings, 'EMAIL_HOST', ''):
        try:
            send_mail(
                'Tu cuenta de Nexo Retail está lista',
                f'Hola {usuario.first_name or usuario.username}:\n\n'
                f'Ya creamos {tenant.nombre} en Nexo Retail. Para entrar, definí tu contraseña en este link '
                f'(se puede usar una sola vez):\n\n{link}\n\nTu usuario es: {usuario.username}\n'
                f'Después vas a ingresar en https://{dominio}/login/\n\nEquipo CoreX',
                None, [usuario.email],
            )
            extra['invitacion_enviada'] = True
        except Exception as e:  # noqa: BLE001 - el staff reenvía el link desde el Hub
            extra['advertencias'] = [f'No se pudo enviar el email de invitación: {e}']
    return extra


# ---------------------------------------------------------------------
# Suspensión (COREX_ON_ESTADO)
# ---------------------------------------------------------------------

def al_cambiar_estado(tenant, estado, motivo=''):
    activo = estado not in ('suspendido', 'baja')
    if tenant.activo != activo:
        tenant.activo = activo
        tenant.save(update_fields=['activo'])


# ---------------------------------------------------------------------
# Métricas diarias (COREX_METRICS_COLLECTOR) — corre dentro del schema
# ---------------------------------------------------------------------

def recolectar(fecha):
    from construccion.models import SolicitudObra
    from productos.models import Producto
    from sales.models import Cliente as ClienteVenta
    from sales.models import Envio, Presupuesto, Venta

    inicio = timezone.make_aware(datetime.combine(fecha, time.min))
    fin = timezone.make_aware(datetime.combine(fecha, time.max))

    ventas = Venta.objects.filter(fecha__range=(inicio, fin)).aggregate(n=Count('id'), total=Sum('totales'))
    presupuestos = Presupuesto.objects.filter(fecha_creacion__range=(inicio, fin)).aggregate(
        n=Count('id'), total=Sum('total'))
    return {
        'ventas_cantidad': ventas['n'] or 0,
        'ventas_monto': float(ventas['total'] or 0),
        'comprobantes_arca': Venta.objects.filter(fecha__range=(inicio, fin)).exclude(cae__isnull=True).exclude(cae='').count(),
        'presupuestos': presupuestos['n'] or 0,
        'presupuestos_monto': float(presupuestos['total'] or 0),
        'solicitudes_web': SolicitudObra.objects.filter(creada__range=(inicio, fin)).count(),
        'envios_entregados': Envio.objects.filter(fecha_programada=fecha, estado='E').count(),
        'productos': Producto.objects.count(),
        'productos_obra': Producto.objects.exclude(rol_construccion='').count(),
        'clientes': ClienteVenta.objects.count(),
        'usuarios': get_user_model().objects.filter(is_active=True).count(),
    }
