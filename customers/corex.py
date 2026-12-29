"""
Ganchos de Nexo Retail para el agente de CoreX (corex_agent).

El Hub de CoreX llama a /corex/v1/ (en el dominio público) para crear,
suspender y medir corralones. Acá se adapta ese contrato a los modelos
de Nexo Retail. Configuración en settings.py (COREX_*).
"""
import logging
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

logger = logging.getLogger(__name__)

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
# Administrador del corralón (COREX_ADMIN_FACTORY) e invitaciones
# ---------------------------------------------------------------------

# motivo: (asunto, primer párrafo, pedido)
TEXTOS_INVITACION = {
    'alta': ('Tu cuenta de Nexo Retail está lista',
             'Ya creamos {corralon} en Nexo Retail.',
             'Para entrar, definí tu contraseña en este link'),
    'reenvio': ('Tu acceso a Nexo Retail',
                'Te mandamos de nuevo el acceso a {corralon} en Nexo Retail.',
                'Para entrar, definí tu contraseña en este link'),
    'blanqueo': ('Elegí una contraseña nueva para Nexo Retail',
                 'El equipo de CoreX blanqueó la contraseña de tu usuario en {corralon}. La anterior ya no sirve.',
                 'Elegí tu contraseña nueva en este link'),
}


def _dominio_principal(tenant):
    from .models import Domain
    return Domain.objects.filter(tenant=tenant, is_primary=True).values_list('domain', flat=True).first()


def link_acceso(tenant, usuario, nueva):
    """Link para definir la contraseña (nueva) o para ingresar. Se llama dentro del schema del corralón."""
    dominio = _dominio_principal(tenant)
    if not dominio:
        return ''
    if not nueva:
        return f'https://{dominio}/login/'
    uid = urlsafe_base64_encode(force_bytes(usuario.pk))
    return f'https://{dominio}/cuenta/definir/{uid}/{default_token_generator.make_token(usuario)}/'


def enviar_invitacion(tenant, usuario, motivo='alta'):
    """
    Manda el link de un solo uso para definir la contraseña (motivo: clave de TEXTOS_INVITACION).
    Se llama dentro del schema del corralón. Devuelve (enviado, link, error).
    """
    dominio = _dominio_principal(tenant)
    if not dominio:
        return False, '', 'El corralón no tiene un dominio principal.'
    link = link_acceso(tenant, usuario, True)
    if not usuario.email:
        return False, link, f'El usuario {usuario.username} no tiene email cargado.'
    if not getattr(settings, 'EMAIL_HOST', ''):
        return False, link, 'Falta configurar el correo de Nexo Retail (EMAIL_HOST en el .env).'
    asunto, intro, pedido = TEXTOS_INVITACION[motivo]
    try:
        send_mail(
            asunto,
            f'Hola {usuario.first_name or usuario.username}:\n\n'
            f'{intro.format(corralon=tenant.nombre)} {pedido} '
            f'(vence en unos días y se puede usar una sola vez):\n\n{link}\n\nTu usuario es: {usuario.username}\n'
            f'Después vas a ingresar en https://{dominio}/login/\n\nEquipo CoreX',
            None, [usuario.email],
        )
    except Exception as e:  # noqa: BLE001 - el motivo queda en el log y el link vuelve al Hub
        logger.warning('No se pudo enviar la invitación de %s: %s', tenant.schema_name, e)
        return False, link, f'No se pudo enviar el email de invitación: {e}'
    return True, link, ''


def crear_admin(tenant, admin):
    """
    Crea el administrador SIN contraseña y le manda (o devuelve) un link de un
    solo uso para que la defina. Nunca viaja una contraseña al Hub.
    """
    if not admin or not admin.get('username'):
        return {}

    User = get_user_model()
    with schema_context(tenant.schema_name):
        usuario, creado = User.objects.get_or_create(username=admin['username'][:150], defaults={
            'email': admin.get('email', ''), 'first_name': (admin.get('nombre') or '')[:150],
            'is_staff': True, 'is_superuser': True,
        })
        if creado:
            usuario.set_unusable_password()
            usuario.save()
        enviado, link, error = enviar_invitacion(tenant, usuario)

    extra = {'link_invitacion': link} if link else {}
    if enviado:
        extra['invitacion_enviada'] = True
    else:
        extra['advertencias'] = [error]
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

    ventas = Venta.vigentes.filter(fecha__range=(inicio, fin)).aggregate(n=Count('id'), total=Sum('totales'))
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


def opinante(request):
    """COREX_OPINIONES_IDENTIDAD (corex_opiniones.py): quién opina. La cuenta demo no opina."""
    u, t = request.user, request.tenant
    if not u.is_authenticated or t.schema_name in ('public', *settings.COREX_SCHEMAS_DEMO):
        return None
    return {'usuario_id': u.pk, 'usuario': u.username, 'nombre': u.get_full_name(), 'rol': getattr(getattr(u, 'empleado_perfil', None), 'rol', ''),
            'desde': u.date_joined, 'tenant': t.schema_name, 'tenant_nombre': t.nombre}
