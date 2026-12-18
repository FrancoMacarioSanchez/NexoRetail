"""Chequeo previo a salir a producción. Uso: python manage.py check_production [--ping]"""
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Revisa la configuración de producción de Nexo Retail (seguridad, Hub, Jarvis, email, corralones).'

    def add_arguments(self, parser):
        parser.add_argument('--ping', action='store_true', help='Además probar la conexión con el Hub y con Jarvis')

    def handle(self, *args, **o):
        self.errors = self.warnings = 0
        s = settings
        self._check(not s.DEBUG, 'DEBUG está apagado', 'DEBUG=True: nunca en producción')
        self._check(len(s.SECRET_KEY) >= 40 and 'desarrollo' not in s.SECRET_KEY, 'SECRET_KEY larga y propia',
                    "SECRET_KEY corta o de ejemplo (generá una: python -c 'import secrets;print(secrets.token_urlsafe(50))')")
        self._check('*' not in s.ALLOWED_HOSTS, 'ALLOWED_HOSTS sin comodín *', 'ALLOWED_HOSTS acepta cualquier host')
        self._check(any(x.startswith('https://') for x in s.CSRF_TRUSTED_ORIGINS), 'CSRF_TRUSTED_ORIGINS con https',
                    'Agregá https://*.corexit.tech a CSRF_TRUSTED_ORIGINS (si no, falla el login detrás de Nginx)')
        self._check(len(s.COREX_AGENT_TOKEN) >= 24, 'COREX_AGENT_TOKEN (Hub → Nexo Retail)',
                    'Falta COREX_AGENT_TOKEN: el Hub no puede crear ni suspender corralones')
        self._check(bool(s.COREX_HUB_URL and s.COREX_HUB_INGEST_TOKEN), 'COREX_HUB_URL + COREX_HUB_INGEST_TOKEN',
                    'Sin COREX_HUB_INGEST_TOKEN no se pueden empujar métricas (el pull del Hub igual funciona)', warn=True)
        self._check(s.COREX_HUB_URL.startswith('https://'), 'Hub por https', 'COREX_HUB_URL debería ser https', warn=True)
        self._check(not getattr(s, 'COREX_DB_EDITABLE', False), 'Edición de la base desde el Hub apagada',
                    'COREX_DB_EDITABLE=True: el panel dev del Hub puede escribir filas', warn=True)
        self._check(bool(s.JARVIS_API_KEY), 'Jarvis configurado (JARVIS_API_KEY)',
                    'Sin JARVIS_API_KEY no hay chatbot ni lectura de facturas', warn=True)
        self._check(bool(s.EMAIL_HOST), 'SMTP configurado',
                    'Sin EMAIL_HOST el link de invitación del administrador vuelve al Hub en vez de mandarse por mail',
                    warn=True)
        self._check(s.STATIC_ROOT.exists(), 'collectstatic hecho', 'Falta python manage.py collectstatic --noinput')

        from django.contrib.auth import get_user_model
        from django_tenants.utils import get_public_schema_name, schema_context
        from customers.models import Client, Domain

        publico = get_public_schema_name()
        self._check(Client.objects.filter(schema_name=publico).exists(), 'Tenant público creado',
                    'Falta el tenant público: python manage.py nexo_dominio_publico rtlapi.corexit.tech')
        self._check(Domain.objects.filter(tenant__schema_name=publico).exclude(domain__endswith='onrender.com').exists(),
                    'Dominio público propio', 'El tenant público no tiene un dominio de CoreX', warn=True)
        # Usuarios con contraseñas de fábrica (el viejo init_db.py creaba admin/admin1234)
        User = get_user_model()
        inseguros = []
        for tenant in Client.objects.all():
            with schema_context(tenant.schema_name):
                for u in User.objects.filter(username__in=['admin', 'administrador', 'test']):
                    if u.has_usable_password() and any(u.check_password(p) for p in ('admin1234', 'admin', '123456')):
                        inseguros.append(f'{tenant.schema_name}:{u.username}')
        self._check(not inseguros, 'Sin usuarios con contraseña de fábrica',
                    f'Cambiá la contraseña (o borrá) estos usuarios: {", ".join(inseguros)}')
        self.stdout.write(f'  · Corralones: {Client.objects.exclude(schema_name=publico).count()}')

        if o['ping']:
            self._ping()

        self.stdout.write('\n— check --deploy de Django —')
        try:
            call_command('check', deploy=True)
        except Exception as e:  # noqa: BLE001
            self.errors += 1
            self.stdout.write(self.style.ERROR(str(e)))
        msg = f'\n{self.errors} error(es), {self.warnings} advertencia(s).'
        self.stdout.write(self.style.ERROR(msg) if self.errors else self.style.SUCCESS(msg))
        if self.errors:
            raise SystemExit(1)

    def _ping(self):
        import requests
        s = settings
        try:
            r = requests.get(s.COREX_HUB_URL.rstrip('/') + '/', timeout=10)
            self._check(r.status_code < 500, 'El Hub responde', f'El Hub respondió {r.status_code}')
        except requests.RequestException as e:
            self._check(False, '', f'El Hub no responde: {e}')
        if s.JARVIS_API_KEY:
            try:
                r = requests.get(s.JARVIS_URL.rstrip('/') + '/api/v1/jarvis/consumo/', timeout=10)
                self._check(r.status_code < 500, 'Jarvis responde', f'Jarvis respondió {r.status_code}', warn=True)
            except requests.RequestException as e:
                self._check(False, '', f'Jarvis no responde: {e}', warn=True)

    def _check(self, cond, ok_msg, bad_msg, warn=False):
        if cond:
            self.stdout.write(self.style.SUCCESS(f'  ✔ {ok_msg}'))
        elif warn:
            self.warnings += 1
            self.stdout.write(self.style.WARNING(f'  ! {bad_msg}'))
        else:
            self.errors += 1
            self.stdout.write(self.style.ERROR(f'  ✘ {bad_msg}'))
