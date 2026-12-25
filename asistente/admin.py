from django.contrib import admin

from .models import Borrador, NombreAprendido


@admin.register(Borrador)
class BorradorAdmin(admin.ModelAdmin):
    list_display = ('id', 'tipo', 'estado', 'usuario', 'creado', 'resuelto')
    list_filter = ('tipo', 'estado')
    readonly_fields = ('usuario', 'tipo', 'datos', 'estado', 'creado', 'resuelto')

    def has_add_permission(self, request):
        return False


@admin.register(NombreAprendido)
class NombreAprendidoAdmin(admin.ModelAdmin):
    list_display = ('texto', 'producto', 'actualizado')
    search_fields = ('texto', 'producto__nombre')
    raw_id_fields = ('producto',)
