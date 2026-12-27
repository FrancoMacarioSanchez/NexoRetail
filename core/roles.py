"""
Qué puede hacer cada rol dentro de un corralón (decisión de Franco, 2026-12-26):
gerencia ve todo; ventas, presupuestos y clientes; caja, cobros; depósito, stock y envíos.
Nadie más que gerencia ve costos ni márgenes.

Todo lo que no figura acá es solo de gerencia: una pantalla o una acción nueva nace cerrada.
"""
from django.core.exceptions import PermissionDenied
from django.db import connection

GERENCIA, VENTAS, CAJA, DEPOSITO, SIN_ACCESO = 'ADMIN', 'VENDEDOR', 'CAJA', 'LOGISTICA', ''

# Nombres de URL que puede abrir cualquiera que entró, sea cual sea su rol.
COMUNES = {
    'dashboard', 'opiniones', 'login', 'logout', 'definir_password', 'olvide', 'olvide_enviado', 'healthz',
    'calculadora_publica', 'calculadora_publica_calcular', 'calculadora_publica_solicitar', 'calculadora_publica_informe',
    'empleado-list', 'empleado-detail',  # la API ya deja leer a todos y escribir solo a gerencia
    'jarvis_estado', 'jarvis_mensaje', 'jarvis_productos', 'jarvis_confirmar', 'jarvis_descartar', 'jarvis_limpiar',
}

_PRESUPUESTOS = {
    'presupuestos', 'presupuesto_detalle', 'presupuesto_convertir', 'ventas', 'venta_detalle',
    'descargar_factura_pdf', 'descargar_remito_pdf', 'clientes', 'cliente_detalle', 'api_detalle_cliente',
}

PANTALLAS = {
    VENTAS: _PRESUPUESTOS | {
        'venta_pedir_cae',
        'pos_presupuesto', 'presupuesto_editar', 'actualizar_precios_presupuesto', 'api_buscar_productos',
        'cliente_crear', 'cliente_editar', 'envio_crear_editar', 'inventario',
        'obra_previsualizador', 'obra_calcular', 'obra_mezclas', 'obra_solicitudes', 'obra_solicitud_estado',
        'obra_informe', 'obra_informe_presupuesto',
    },
    CAJA: _PRESUPUESTOS | {'venta_pedir_cae'},
    DEPOSITO: {
        'inventario', 'compras', 'compra_detalle', 'compra_recibir', 'venta_detalle', 'descargar_remito_pdf',
        'envios_pendientes', 'envio_crear_editar', 'cambiar_estado_envio', 'vehiculos_list', 'choferes_list',
    },
    SIN_ACCESO: set(),
}
# Depósito abre la venta para ver qué hay que entregar, sin cambiar nada en ella.
SOLO_LECTURA = {DEPOSITO: {'venta_detalle'}}

# Acciones de Jarvis. Las de compras, precios y ganancia muestran costos: solo gerencia.
_JARVIS_TODOS = {'responder', 'ir_a', 'buscar_productos', 'calcular_superficie'}
ACCIONES = {
    VENTAS: _JARVIS_TODOS | {'calcular_obra', 'armar_presupuesto', 'ver_presupuestos', 'crear_cliente',
                             'ver_cliente', 'ver_deudas', 'ver_envios'},
    CAJA: _JARVIS_TODOS | {'ver_presupuestos', 'ver_cliente', 'ver_deudas'},
    DEPOSITO: _JARVIS_TODOS | {'ver_envios'},
    SIN_ACCESO: set(),
}


class _Todo:
    """Conjunto que lo contiene todo (gerencia)."""
    def __contains__(self, _):
        return True


def rol_de(usuario):
    """Rol efectivo. Un usuario sin ficha de empleado queda como vendedor; uno dado de baja, sin acceso."""
    if usuario.is_superuser:
        return GERENCIA
    if connection.schema_name == 'public':
        return SIN_ACCESO
    perfil = getattr(usuario, 'empleado_perfil', None)
    if perfil is None:
        return VENTAS
    if not perfil.activo:
        return SIN_ACCESO
    return perfil.rol if perfil.rol in (GERENCIA, VENTAS, CAJA, DEPOSITO) else SIN_ACCESO


def es_gerencia(usuario):
    return rol_de(usuario) == GERENCIA


def pantallas(usuario):
    rol = rol_de(usuario)
    return _Todo() if rol == GERENCIA else COMUNES | PANTALLAS[rol]


def puede_accion(usuario, clave):
    rol = rol_de(usuario)
    return rol == GERENCIA or clave in ACCIONES[rol]


class RolMiddleware:
    """Corta en el servidor las pantallas y APIs que el rol no tiene. El menú solo las esconde."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        usuario = getattr(request, 'user', None)
        if not usuario or not usuario.is_authenticated or connection.schema_name == 'public':
            return None  # sin sesión decide cada vista (login_required, permisos de la API)
        match = request.resolver_match
        if match.namespace == 'admin':
            return None  # el admin de Django tiene sus propios permisos
        rol = rol_de(usuario)
        if rol == GERENCIA or match.url_name in COMUNES:
            return None
        if match.url_name not in PANTALLAS[rol]:
            raise PermissionDenied
        if request.method not in ('GET', 'HEAD') and match.url_name in SOLO_LECTURA.get(rol, ()):
            raise PermissionDenied
        return None
