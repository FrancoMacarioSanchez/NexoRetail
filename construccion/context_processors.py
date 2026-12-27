from django.conf import settings
from django.db import DatabaseError

from core.roles import es_gerencia, pantallas


def nexo(request):
    """Datos que usa el layout en todas las pantallas internas."""
    datos = {'nx_solicitudes_nuevas': 0, 'nx_rol': '', 'nx_jarvis': bool(settings.JARVIS_API_KEY)}
    usuario = getattr(request, 'user', None)
    if not usuario or not usuario.is_authenticated:
        return datos

    datos['nx_puede'] = pantallas(usuario)
    datos['nx_gerencia'] = es_gerencia(usuario)
    perfil = getattr(usuario, 'empleado_perfil', None)
    try:
        datos['nx_rol'] = perfil.get_rol_display() if perfil else ('Administrador' if usuario.is_superuser else 'Usuario')
    except DatabaseError:
        datos['nx_rol'] = 'Usuario'

    try:
        from .models import SolicitudObra
        datos['nx_solicitudes_nuevas'] = SolicitudObra.objects.filter(estado='NUEVA').count()
    except DatabaseError:
        # Esquema público de django-tenants (sin tablas del tenant)
        pass
    return datos
