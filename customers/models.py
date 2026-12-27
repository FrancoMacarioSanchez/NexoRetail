from django.db import models
from django_tenants.models import TenantMixin, DomainMixin

class Client(TenantMixin):
    CONDICION_FISCAL_CHOICES = [
        ('RI', 'Responsable Inscripto'),
        ('MT', 'Monotributista'),
        ('EX', 'Exento'),
        ('CF', 'Consumidor Final'),
    ]
    
    # 1. Datos del Corralón / Mayorista (Tu cliente del SaaS)
    nombre = models.CharField(max_length=100, help_text="Nombre de fantasía o Razón Social")
    cuit = models.CharField(max_length=20, blank=True, null=True, help_text="CUIT emisor sin guiones (Ej: 20111111112)")
    telefono = models.CharField(max_length=50, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    direccion = models.CharField(blank=True, null=True, default="generic")
    condicion_fiscal = models.CharField(max_length=2, choices=CONDICION_FISCAL_CHOICES, default='CF')
    
    ingresos_brutos = models.CharField('Ingresos Brutos', max_length=30, blank=True, default='')
    inicio_actividades = models.DateField('Inicio de actividades', blank=True, null=True)
    texto_comprobantes = models.TextField('Condiciones al pie de los comprobantes', blank=True, default='',
                                          help_text="Plazos de entrega, cambios y devoluciones")

    # 2. Configuración de Facturación (ARCA)
    punto_venta = models.CharField(max_length=5, blank=True, null=True, help_text="Ej: 0004")
    delegacion_aprobada = models.BooleanField(default=False, help_text="Marcar como True cuando se apruebe la delegación en AFIP")
    api_key_arca = models.CharField(max_length=255, blank=True, null=True, help_text="API Key para el microservicio de FacturAR")
    
    # 3. Control de Suscripción del SaaS
    activo = models.BooleanField(default=True, help_text="Si es False, se le bloquea el acceso al sistema")
    creado_el = models.DateField(auto_now_add=True)
    pagado_hasta = models.DateField(null=True, blank=True, help_text="Fecha de vencimiento de la suscripción")

    # 4. Configuraciones automáticas de django-tenants
    auto_create_schema = True 
    auto_drop_schema = False  

    def __str__(self):
        return self.nombre

class Domain(DomainMixin):
    pass