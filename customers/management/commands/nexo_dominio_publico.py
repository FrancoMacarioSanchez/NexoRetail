"""
Deja listo el dominio público de Nexo Retail (schema public), donde el Hub
de CoreX llama a la API /corex/v1/.

    python manage.py nexo_dominio_publico retail.corexit.tech
"""
from django.core.management.base import BaseCommand

from customers.models import Client, Domain


class Command(BaseCommand):
    help = 'Crea (o completa) el tenant public y le asigna el dominio de la API del Hub'

    def add_arguments(self, parser):
        parser.add_argument('dominio')

    def handle(self, *args, dominio, **o):
        public, creado = Client.objects.get_or_create(schema_name='public', defaults={'nombre': 'Nexo Retail'})
        if creado:
            self.stdout.write('Tenant public creado.')
        otro = Domain.objects.filter(domain=dominio).exclude(tenant=public).first()
        if otro:
            self.stderr.write(self.style.ERROR(f'{dominio} ya es de {otro.tenant.schema_name}; elegí otro.'))
            return
        Domain.objects.filter(tenant=public, is_primary=True).exclude(domain=dominio).update(is_primary=False)
        Domain.objects.update_or_create(domain=dominio, defaults={'tenant': public, 'is_primary': True})
        self.stdout.write(self.style.SUCCESS(
            f'Listo. API del Hub: https://{dominio}/corex/v1/  (probá /corex/v1/health/ con el token)'))
