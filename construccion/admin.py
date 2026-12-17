from django.contrib import admin

from .models import Mezcla


@admin.register(Mezcla)
class MezclaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'uso', 'cemento_kg_m3', 'cal_kg_m3', 'arena_m3_m3', 'piedra_m3_m3', 'activo')
    list_filter = ('uso', 'activo')
    list_editable = ('activo',)


from .models import SolicitudObra  # noqa: E402


@admin.register(SolicitudObra)
class SolicitudObraAdmin(admin.ModelAdmin):
    list_display = ('id', 'creada', 'nombre', 'telefono', 'email', 'estado')
    list_filter = ('estado',)
    search_fields = ('nombre', 'telefono', 'email')
