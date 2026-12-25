from django.urls import path

from . import views

urlpatterns = [
    path('estado/', views.estado_view, name='jarvis_estado'),
    path('mensaje/', views.mensaje_view, name='jarvis_mensaje'),
    path('productos/', views.productos_view, name='jarvis_productos'),
    path('confirmar/', views.confirmar_view, name='jarvis_confirmar'),
    path('descartar/', views.descartar_view, name='jarvis_descartar'),
    path('limpiar/', views.limpiar_view, name='jarvis_limpiar'),
]
