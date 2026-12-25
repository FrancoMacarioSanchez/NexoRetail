from django.contrib import admin

from .models import Compra, DetalleCompra


class DetalleCompraInline(admin.TabularInline):
    model = DetalleCompra
    extra = 0
    raw_id_fields = ('producto',)


@admin.register(Compra)
class CompraAdmin(admin.ModelAdmin):
    list_display = ('id', 'nombre_proveedor', 'estado', 'fecha', 'comprobante')
    list_filter = ('estado',)
    search_fields = ('proveedor__nombre', 'proveedor_nombre', 'comprobante')
    inlines = [DetalleCompraInline]
