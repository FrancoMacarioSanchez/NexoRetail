from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import ClienteViewSet, PresupuestoViewSet, DetallePresupuestoViewSet, VentaViewSet, cliente_crear_editar_view, clientes_view, api_buscar_productos,api_detalle_cliente, presupuesto_detalle_view
from . import views
router = DefaultRouter()
router.register(r'clientes', ClienteViewSet)
router.register(r'presupuestos', PresupuestoViewSet)
router.register(r'detalles-presupuesto', DetallePresupuestoViewSet)
router.register(r'ventas', VentaViewSet)

urlpatterns = [
    path('', include(router.urls)),
    path('configuracion/medios-pago/', views.medios_pago_list_view, name='medios_pago_list'),
    path('configuracion/medios-pago/nuevo/', views.medio_pago_form_view, name='medio_pago_crear'),
    path('configuracion/medios-pago/editar/<int:pk>/', views.medio_pago_form_view, name='medio_pago_editar'),
]