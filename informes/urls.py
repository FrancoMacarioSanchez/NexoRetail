from django.urls import path

from . import views

urlpatterns = [
    path('', views.informes_view, name='informes'),
]
