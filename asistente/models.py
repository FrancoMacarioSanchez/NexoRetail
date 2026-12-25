from django.conf import settings
from django.db import models

from productos.models import Producto


class Mensaje(models.Model):
    """Charla de cada persona con Jarvis: se ve al cambiar de pantalla y le da memoria."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mensajes_jarvis')
    propio = models.BooleanField(default=False)  # True: lo escribió la persona
    texto = models.TextField(blank=True, default='')
    tarjeta = models.JSONField(default=dict, blank=True)  # lo que dibuja el chat: tabla, enlaces, borrador…
    accion = models.CharField(max_length=40, blank=True, default='')
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        indexes = [models.Index(fields=['usuario', '-id'])]


class Borrador(models.Model):
    """Algo que Jarvis preparó y todavía no hizo: no cambia nada hasta que la persona lo confirma."""

    ABIERTO, HECHO, DESCARTADO = 'ABIERTO', 'HECHO', 'DESCARTADO'

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='borradores_jarvis')
    tipo = models.CharField(max_length=20)  # ver BORRADORES en borradores.py
    datos = models.JSONField(default=dict)
    estado = models.CharField(max_length=10, default=ABIERTO)
    creado = models.DateTimeField(auto_now_add=True)
    resuelto = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']


class Calculo(models.Model):
    """Último cálculo de obra de cada persona: permite pedir «armame el presupuesto con eso»."""

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='calculo_jarvis')
    proyecto = models.JSONField(default=dict)
    actualizado = models.DateTimeField(auto_now=True)


class NombreAprendido(models.Model):
    """Cómo llama cada proveedor a un producto. Se aprende al confirmar una factura y la próxima ya lo reconoce."""

    texto = models.CharField(max_length=255, unique=True)  # normalizado
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name='nombres_aprendidos')
    actualizado = models.DateTimeField(auto_now=True)
