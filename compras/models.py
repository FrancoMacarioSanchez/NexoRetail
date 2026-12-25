from django.conf import settings
from django.db import models
from django.db.models import F, Sum
from django.utils import timezone

from productos.models import Producto, Proveedor


class Compra(models.Model):
    """Compra de mercadería a un proveedor: se pide, llega (toda o por partes) y suma stock al recibirla."""

    PEDIDA, PARCIAL, RECIBIDA, CANCELADA = 'PEDIDA', 'PARCIAL', 'RECIBIDA', 'CANCELADA'
    ESTADO_CHOICES = [
        (PEDIDA, 'Pedida'),
        (PARCIAL, 'Recibida en parte'),
        (RECIBIDA, 'Recibida'),
        (CANCELADA, 'Cancelada'),
    ]
    PENDIENTES = (PEDIDA, PARCIAL)

    # Se puede borrar un proveedor sin perder la historia: queda el nombre.
    proveedor = models.ForeignKey(Proveedor, on_delete=models.SET_NULL, null=True, blank=True, related_name='compras')
    proveedor_nombre = models.CharField(max_length=200, blank=True, default='')
    SEPARADOR = ' · '

    estado = models.CharField(max_length=10, choices=ESTADO_CHOICES, default=PEDIDA)
    fecha = models.DateField(default=timezone.localdate)
    fecha_esperada = models.DateField(null=True, blank=True)
    recibida_el = models.DateTimeField(null=True, blank=True)
    comprobante = models.CharField('Factura o remito', max_length=250, blank=True, default='', help_text='Si llegó en varias entregas, uno por entrega.')
    notas = models.TextField(blank=True, default='')
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return f'Compra #{self.pk} - {self.nombre_proveedor}'

    @property
    def nombre_proveedor(self):
        return self.proveedor.nombre if self.proveedor else (self.proveedor_nombre or 'Sin proveedor')

    @property
    def pendiente(self):
        return self.estado in self.PENDIENTES

    @property
    def comprobantes(self):
        return [c for c in self.comprobante.split(self.SEPARADOR) if c]

    def sumar_comprobante(self, numero):
        if numero and numero.lower() not in [c.lower() for c in self.comprobantes]:
            self.comprobante = self.SEPARADOR.join([*self.comprobantes, numero[:60]])[:250]

    @property
    def version(self):
        """Cambia con cada recepción: evita cargar dos veces la misma."""
        return self.recibida_el.isoformat() if self.recibida_el else ''

    @property
    def total(self):
        """Neto, sin IVA (igual que el costo de los productos)."""
        return self.detalles.aggregate(t=Sum(F('cantidad') * F('costo_unitario')))['t'] or 0


class DetalleCompra(models.Model):
    compra = models.ForeignKey(Compra, on_delete=models.CASCADE, related_name='detalles')
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name='compras')
    cantidad = models.DecimalField(max_digits=12, decimal_places=2)
    cantidad_recibida = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    costo_unitario = models.DecimalField(max_digits=12, decimal_places=2, default=0, help_text='Sin IVA')

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'{self.cantidad} x {self.producto.nombre}'

    @property
    def subtotal(self):
        return self.cantidad * self.costo_unitario

    @property
    def falta(self):
        return max(self.cantidad - self.cantidad_recibida, 0)
