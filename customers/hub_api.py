"""
Acciones del Hub sobre el acceso del dueño (Panel dev → Tenants: «Reenviar invitación» y «Blanquear contraseña»).

    POST corex/v1/tenants/<schema>/reenviar-invitacion/   manda de nuevo el link para definir la contraseña
    POST corex/v1/tenants/<schema>/blanquear-usuario/     invalida la contraseña y manda el link para elegir otra

Body opcional {"username": "..."}; sin él, el primer administrador activo del corralón.
Respuesta: {ok, enviado, usuario, link?, detalle?} (link y detalle solo si el mail no salió).
"""
from django.contrib.auth import get_user_model
from django.http import JsonResponse
from django_tenants.utils import schema_context

from corex_agent.views import _error, _tenant_o_404, api

from .corex import enviar_invitacion, link_acceso


def _mandar_acceso(datos, schema, motivo, blanquear=False):
    tenant, err = _tenant_o_404(schema)
    if err:
        return err
    username = str(datos.get('username') or '').strip()
    with schema_context(schema):
        usuarios = get_user_model().objects.filter(is_active=True)
        if username:
            usuario = usuarios.filter(username=username).first()
        else:
            usuario = usuarios.filter(is_superuser=True).order_by('date_joined', 'pk').first()
        if not usuario:
            return _error('No hay un usuario para invitar', 404)
        if blanquear:
            usuario.set_unusable_password()
            usuario.save(update_fields=['password'])
        enviado, link, detalle = enviar_invitacion(tenant, usuario, motivo)
        respuesta = {'ok': True, 'enviado': enviado, 'usuario': usuario.username}
    if not enviado:  # el Hub le muestra el link al staff para que se lo pase al cliente
        respuesta.update(link=link, detalle=detalle)
    return JsonResponse(respuesta)


@api(['POST'])
def reenviar_invitacion(request, datos, schema):
    return _mandar_acceso(datos, schema, 'reenvio')


@api(['POST'])
def blanquear_usuario(request, datos, schema):
    return _mandar_acceso(datos, schema, 'blanqueo', blanquear=True)


@api(['POST'])
def entrada(request, datos, schema):
    """A dónde mandar a quien acaba de contratar: crear la contraseña (nueva) o ingresar. No manda mail."""
    tenant, err = _tenant_o_404(schema)
    if err:
        return err
    with schema_context(tenant.schema_name):
        usuario = get_user_model().objects.filter(is_active=True, is_superuser=True).order_by('date_joined', 'pk').first()
        if not usuario:
            return _error('No hay un usuario administrador', 404)
        nueva = not usuario.has_usable_password()
        url = link_acceso(tenant, usuario, nueva)
    if not url:
        return _error('El corralón no tiene un dominio principal', 409)
    return JsonResponse({'ok': True, 'url': url, 'nueva': nueva, 'usuario': usuario.username})
