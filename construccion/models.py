from django.db import models


class Mezcla(models.Model):
    """
    Dosificación de una mezcla (mortero u hormigón) expresada por m³
    de mezcla terminada. Cada corralón (tenant) puede ajustar sus
    valores; vienen precargados con valores de referencia.
    """

    USO_CHOICES = [
        ('MAMPOSTERIA', 'Asiento de mampostería'),
        ('REVOQUE_GRUESO', 'Revoque grueso'),
        ('REVOQUE_FINO', 'Revoque fino'),
        ('CONTRAPISO', 'Contrapiso'),
        ('HORMIGON', 'Hormigón (losa, platea, viga, columna)'),
    ]

    nombre = models.CharField(max_length=120)
    uso = models.CharField(max_length=20, choices=USO_CHOICES)
    descripcion = models.CharField(max_length=255, blank=True, default='')

    cemento_kg_m3 = models.DecimalField('Cemento (kg/m³)', max_digits=8, decimal_places=2, default=0)
    cal_kg_m3 = models.DecimalField('Cal (kg/m³)', max_digits=8, decimal_places=2, default=0)
    arena_m3_m3 = models.DecimalField('Arena (m³/m³)', max_digits=6, decimal_places=3, default=0)
    piedra_m3_m3 = models.DecimalField('Piedra / cascote (m³/m³)', max_digits=6, decimal_places=3, default=0)

    activo = models.BooleanField(default=True)
    orden = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['uso', 'orden', 'nombre']
        verbose_name = 'Mezcla'
        verbose_name_plural = 'Mezclas'

    def __str__(self):
        return self.nombre

    def como_dict(self):
        return {
            'id': self.id,
            'nombre': self.nombre,
            'uso': self.uso,
            'descripcion': self.descripcion,
            'cemento_kg_m3': float(self.cemento_kg_m3),
            'cal_kg_m3': float(self.cal_kg_m3),
            'arena_m3_m3': float(self.arena_m3_m3),
            'piedra_m3_m3': float(self.piedra_m3_m3),
        }


class SolicitudObra(models.Model):
    """Pedido de presupuesto que deja un cliente desde la calculadora pública."""

    ESTADO_CHOICES = [
        ('NUEVA', 'Nueva'),
        ('CONTACTADA', 'Contactada'),
        ('PRESUPUESTADA', 'Presupuestada'),
        ('DESCARTADA', 'Descartada'),
    ]

    creada = models.DateTimeField(auto_now_add=True)
    nombre = models.CharField(max_length=120)
    telefono = models.CharField(max_length=40, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    mensaje = models.TextField(blank=True, default='')

    proyecto = models.JSONField(default=dict, help_text="Elementos de la obra tal como los cargó el cliente")
    materiales = models.JSONField(default=list, help_text="Materiales calculados al momento de la solicitud")

    estado = models.CharField(max_length=15, choices=ESTADO_CHOICES, default='NUEVA')
    notas_internas = models.TextField(blank=True, default='')
    ip = models.GenericIPAddressField(blank=True, null=True)

    class Meta:
        ordering = ['-creada']
        verbose_name = 'Solicitud de obra'
        verbose_name_plural = 'Solicitudes de obra'

    def __str__(self):
        return f'Solicitud #{self.pk} - {self.nombre}'

    @property
    def resumen_elementos(self):
        nombres = [e.get('nombre') or e.get('tipo', '') for e in (self.proyecto or {}).get('elementos', [])]
        return ', '.join(n for n in nombres if n)[:160]
