from django.urls import path

from . import views

urlpatterns = [
    path('', views.compras_view, name='compras'),
    path('nueva/', views.compra_nueva_view, name='compra_nueva'),
    path('reponer/', views.reposicion_view, name='compras_reponer'),
    path('productos/', views.buscar_productos_view, name='compras_buscar_productos'),
    path('<int:pk>/', views.compra_detalle_view, name='compra_detalle'),
    path('<int:pk>/recibir/', views.compra_recibir_view, name='compra_recibir'),
    path('<int:pk>/cancelar/', views.compra_cancelar_view, name='compra_cancelar'),
]
