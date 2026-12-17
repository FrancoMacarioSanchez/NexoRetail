from django.urls import path

from . import views

urlpatterns = [
    path('', views.previsualizador_view, name='obra_previsualizador'),
    path('calcular/', views.calcular_view, name='obra_calcular'),
    path('mezclas/', views.mezclas_view, name='obra_mezclas'),
    path('solicitudes/', views.solicitudes_view, name='obra_solicitudes'),
    path('solicitudes/<int:pk>/estado/', views.solicitud_estado_view, name='obra_solicitud_estado'),
    path('informe/', views.informe_view, name='obra_informe'),
    path('presupuesto/<int:pk>/informe/', views.presupuesto_informe_obra_view, name='obra_informe_presupuesto'),
]

# Calculadora pública para clientes (sin login, sin precios)
urlpatterns_publicas = [
    path('', views.calculadora_publica_view, name='calculadora_publica'),
    path('calcular/', views.calcular_publico_view, name='calculadora_publica_calcular'),
    path('solicitar/', views.solicitar_publico_view, name='calculadora_publica_solicitar'),
    path('informe/', views.informe_publico_view, name='calculadora_publica_informe'),
]
