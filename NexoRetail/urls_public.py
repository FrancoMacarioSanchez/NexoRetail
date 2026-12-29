"""
URLs del dominio público de Nexo Retail (schema public, sin corralón).
Acá solo vive la API que usa el Hub de CoreX; el resto redirige a la landing.
"""
from django.conf import settings
from django.contrib import admin
from django.http import HttpResponseRedirect
from django.urls import include, path, re_path

from core.salud import healthz
from customers import hub_api


def a_la_landing(request, *args, **kwargs):
    return HttpResponseRedirect(settings.NEXO_LANDING_URL)


urlpatterns = [
    path('healthz/', healthz),
    path('corex/v1/tenants/<str:schema>/reenviar-invitacion/', hub_api.reenviar_invitacion),
    path('corex/v1/tenants/<str:schema>/entrada/', hub_api.entrada),
    path('corex/v1/tenants/<str:schema>/blanquear-usuario/', hub_api.blanquear_usuario),
    path('corex/v1/', include('corex_agent.urls')),
    path('admin/', admin.site.urls),
    re_path(r'^.*$', a_la_landing),
]
