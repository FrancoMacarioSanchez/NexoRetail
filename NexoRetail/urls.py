from django.contrib import admin
from django.views.generic import TemplateView
from django.urls import path, include
from core.views import dashboard_view
from productos.views import ingreso_stock_view, procesar_factura_ia, guardar_ingreso_stock, crear_producto_ajax
from productos.views import inventario_view, producto_crear_view, producto_crear_editar_view, proveedores_view,categorias_view,proveedor_detalle_view, proveedor_eliminar_view, categoria_eliminar_view,subcategoria_eliminar_view
from sales.views import clientes_view, cliente_crear_editar_view, descargar_remito_pdf,  pos_presupuesto_view, presupuestos_view, api_detalle_cliente, api_buscar_productos, presupuesto_detalle_view, actualizar_precios_presupuesto, presupuesto_editar_view,presupuesto_convertir_view, ventas_view,venta_detalle_view, envio_crear_editar_view,cliente_detalle_view
from sales.views import envios_pendientes_view,cambiar_estado_envio, vehiculos_view,choferes_view, informes_gerencia_view, descargar_factura_pdf, venta_pedir_cae_view, venta_anular_view
from django.contrib.auth.views import LoginView, LogoutView, PasswordResetConfirmView
from construccion.urls import urlpatterns_publicas
from informes.views import informes_view
from core.salud import healthz
from core.olvide import OlvideView
from core.empresa import empresa_view, guia_view
from core.equipo import equipo_view, equipo_form_view
from productos.importar import importar_productos_view, plantilla_productos_view
from corex_opiniones import opiniones

urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('admin/', admin.site.urls),
    path('', dashboard_view, name='dashboard'),
    path('opiniones/', opiniones, name='opiniones'),
    path('inventario/', inventario_view, name='inventario'),
    path('inventario/crear', producto_crear_view, name='producto_crear' ),
    path('inventario/importar/', importar_productos_view, name='importar_productos'),
    path('inventario/importar/plantilla/', plantilla_productos_view, name='plantilla_productos'),
    path('producto/editar/<int:pk>/', producto_crear_editar_view, name='producto_editar'),
    # Proveedores
    path('proveedores/', proveedores_view, name='proveedores_list'),
    path('proveedores/<int:pk>/', proveedor_detalle_view, name='proveedor_detalle'),
    path('proveedores/<int:pk>/eliminar/', proveedor_eliminar_view, name='proveedor_eliminar'),
    
    # Categorías y Subcategorías
    path('categorias/', categorias_view, name='categorias_list'),
    path('categorias/<int:pk>/eliminar/', categoria_eliminar_view, name='categoria_eliminar'),
    path('subcategorias/<int:pk>/eliminar/', subcategoria_eliminar_view, name='subcategoria_eliminar'),
    
    path('compras/', include('compras.urls')),

    path('empresa/', empresa_view, name='empresa'),
    path('primeros-pasos/', guia_view, name='guia'),
    path('equipo/', equipo_view, name='equipo'),
    path('equipo/nuevo/', equipo_form_view, name='equipo_crear'),
    path('equipo/<int:pk>/', equipo_form_view, name='equipo_editar'),

    path('clientes/', clientes_view, name='clientes'),
    path('clientes/nuevo/', cliente_crear_editar_view, name='cliente_crear'),
    path('clientes/editar/<int:pk>/', cliente_crear_editar_view, name='cliente_editar'),
    path('clientes/<int:pk>/', cliente_detalle_view, name='cliente_detalle'),
    
    path('presupuestos/', presupuestos_view, name='presupuestos'),
    path('presupuestos/nuevo/',  pos_presupuesto_view, name='pos_presupuesto'),
    path('presupuestos/<int:pk>/', presupuesto_detalle_view, name='presupuesto_detalle'),
    path('presupuesto/<int:presupuesto_id>/actualizar-precios/', actualizar_precios_presupuesto, name='actualizar_precios_presupuesto'),
    path('presupuestos/editar/<int:pk>/', presupuesto_editar_view, name='presupuesto_editar'),
    path('presupuestos/<int:pk>/convertir/', presupuesto_convertir_view, name='presupuesto_convertir'),
    
    path('ventas/<int:venta_id>/envio/', envio_crear_editar_view, name='envio_crear_editar'),
    path('ventas/', ventas_view, name='ventas'),
    path('ventas/<int:pk>/pdf/', descargar_factura_pdf, name='descargar_factura_pdf'),
    path('ventas/<int:pk>/', venta_detalle_view, name='venta_detalle'),
    
    path('ventas/<int:pk>/factura/', venta_pedir_cae_view, name='venta_pedir_cae'),
    path('ventas/<int:pk>/anular/', venta_anular_view, name='venta_anular'),

    path('envios/', envios_pendientes_view, name='envios_pendientes'),
    path('envios/<int:pk>/cambiar-estado/', cambiar_estado_envio, name='cambiar_estado_envio'),
    path('vehiculos/', vehiculos_view, name='vehiculos_list'),
    path('choferes/', choferes_view, name='choferes_list'),
    
    
    path('informes/', include('informes.urls')),
    path('informes/gerencia/', informes_view, name='informes_gerencia'),

    # Previsualizador de obra (cálculo de materiales)
    path('obra/', include('construccion.urls')),
    path('calculadora/', include(urlpatterns_publicas)),
    
    # Endpoints de la API del SaaS
    path('api/inventario/', include('productos.urls')),
    path('api/comercial/', include('sales.urls')),
    path('api/recursos-humanos/', include('core.urls')),
    path('api/clientes/<int:pk>/detalles/', api_detalle_cliente, name='api_detalle_cliente'),
    path('api/buscar-productos/', api_buscar_productos, name='api_buscar_productos'),
    
    
    # Jarvis
    path('asistente/', include('asistente.urls')),

    path('stock/ingreso/', ingreso_stock_view, name='ingreso_stock'),
    path('stock/ingreso/ia/', procesar_factura_ia, name='procesar_factura_ia'),
    path('stock/ingreso/guardar/', guardar_ingreso_stock, name='guardar_ingreso_stock'),
    path('ingreso-stock/crear-ajax/', crear_producto_ajax, name='crear_producto_ajax'),
    
    path(
    "login/",
    LoginView.as_view(template_name="registration/login.html"),
    name="login"
    ),

    path('cuenta/olvide/', OlvideView.as_view(), name='olvide'),
    path('cuenta/olvide/enviado/', TemplateView.as_view(template_name='registration/olvide_enviado.html'), name='olvide_enviado'),

    # Link de invitación que se manda al administrador de un corralón nuevo (Hub de CoreX)
    path(
        "cuenta/definir/<uidb64>/<token>/",
        PasswordResetConfirmView.as_view(
            template_name="registration/definir_password.html",
            success_url="/",
            post_reset_login=True,
            post_reset_login_backend="django.contrib.auth.backends.ModelBackend",
        ),
        name="definir_password",
    ),

    path(
        "logout/",
        LogoutView.as_view(),
        name="logout"
    ),
    path(
        'ventas/<int:pk>/remito/pdf/',
        descargar_remito_pdf,
        name='descargar_remito_pdf'
    ),
]