"""
Runner de tests de Nexo Retail.

Las apps del corralón (productos, ventas, obras, informes) viven en el schema de cada tenant, no en
`public`. Este runner crea un corralón de prueba (schema `test`, dominio `testserver`, el host que usa
el cliente de tests de Django) y deja la conexión apuntando a ese schema. Así `TestCase` y
`self.client` funcionan como dentro de un corralón real.
"""
from django.db import connection
from django.test.runner import DiscoverRunner

SCHEMA_TEST = 'test'
DOMINIO_TEST = 'testserver'


class NexoTestRunner(DiscoverRunner):
    def setup_databases(self, **kwargs):
        config = super().setup_databases(**kwargs)
        from customers.models import Client, Domain

        connection.set_schema_to_public()
        tenant = Client.objects.filter(schema_name=SCHEMA_TEST).first()
        if tenant is None:
            tenant = Client(schema_name=SCHEMA_TEST, nombre='Corralón de prueba')
            tenant.save(verbosity=0)  # crea el schema y corre las migraciones del tenant
        Domain.objects.get_or_create(domain=DOMINIO_TEST, defaults={'tenant': tenant, 'is_primary': True})
        connection.set_tenant(tenant)
        return config

    def teardown_databases(self, old_config, **kwargs):
        connection.set_schema_to_public()
        super().teardown_databases(old_config, **kwargs)
