"""
Settings de Nexo Retail (CoreX). Multi-tenant con django-tenants: un schema por corralón.
Todo lo sensible y lo que cambia por servidor sale del .env (ver deploy/env.ejemplo y DEPLOY.md).
"""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv
import dj_database_url

# Cargar variables de entorno desde el archivo .env (solo aplica en local)
load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

def _lista(nombre, defecto=''):
    return [x.strip() for x in os.getenv(nombre, defecto).split(',') if x.strip()]

# Jarvis: asistente común de los sistemas CoreX (servicio en el VPS). La clave de Gemini vive allá.
JARVIS_URL = os.getenv('JARVIS_URL', 'http://127.0.0.1:8006')          # servidor a servidor
JARVIS_API_KEY = os.getenv('JARVIS_API_KEY', '')                        # vacío = sin Jarvis (ni avatar ni IA)

# SECURITY WARNING: don't run with debug turned on in production!
# Si DEBUG en el .env es "True", será verdadero, de lo contrario será False.
DEBUG = os.getenv('DEBUG', 'False').lower() in ('true', '1')

SECRET_KEY = os.getenv('SECRET_KEY', '')
if not SECRET_KEY:
    if not DEBUG:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured('Falta SECRET_KEY en el .env (obligatoria con DEBUG apagado).')
    SECRET_KEY = 'solo-desarrollo-no-usar-en-produccion'

# Los corralones viven en rtl<nombre>.corexit.tech: con ".corexit.tech" alcanza para todos.
ALLOWED_HOSTS = _lista('ALLOWED_HOSTS', '*' if DEBUG else '.corexit.tech,localhost,127.0.0.1')
CSRF_TRUSTED_ORIGINS = _lista('CSRF_TRUSTED_ORIGINS', '' if DEBUG else 'https://*.corexit.tech')

# Detrás de Nginx con https. Nginx ya redirige http → https; SECURE_SSL_REDIRECT=True solo si
# Nginx manda X-Forwarded-Proto (si no, queda en bucle).
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = os.getenv('SECURE_SSL_REDIRECT', 'False').lower() in ('true', '1')
    SECURE_REDIRECT_EXEMPT = [r'^healthz/$', r'^corex/v1/health/$']  # chequeos internos por http
    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = 'same-origin'
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = 'DENY'
# Nginx redirige a https (W008) y no pedimos preload de HSTS (W021).
SILENCED_SYSTEM_CHECKS = ['security.W008', 'security.W021']


# ==========================================
# MULTI-TENANCY CONFIGURATION (django-tenants)
# ==========================================

TENANT_MODEL = "customers.Client"
TENANT_DOMAIN_MODEL = "customers.Domain"

# Aplicaciones compartidas (globales)
SHARED_APPS = [
    'django_tenants',
    'customers', # App para gestionar los inquilinos (corralones) y sus dominios
    
    'django.contrib.contenttypes',
    'django.contrib.auth',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.admin',
    'corex_agent',  # API del Hub de CoreX (/corex/v1/) y estado de cada corralón
]

# Aplicaciones que se replican por cada tenant (tus módulos del SaaS)
TENANT_APPS = [
    'django.contrib.contenttypes',
    'django.contrib.auth',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.admin',
    
    # Tus apps del sistema mayorista de construcción:
    'productos',  # Inventario, Proveedores
    'sales',     # Ventas, Presupuestos, Clientes, Envíos
    'core',      # Empleados, Permisos, Informes
    'construccion',  # Previsualizador de obra y cálculo de materiales
    'informes',      # Informes de gestión
    'compras',       # Compras a proveedores, recepción y reposición
    'asistente',     # Jarvis: lo que puede hacer en Nexo Retail
]

INSTALLED_APPS = list(SHARED_APPS) + [
    app for app in TENANT_APPS if app not in SHARED_APPS
]

INSTALLED_APPS.append('rest_framework')
INSTALLED_APPS.append('django.contrib.humanize')

# La API interna (/api/...) es solo para usuarios logueados del corralón
REST_FRAMEWORK = {
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated'],
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework.authentication.SessionAuthentication'],
}

# Caché compartida entre los workers de gunicorn (límite de solicitudes de la calculadora pública)
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache',
        'LOCATION': os.getenv('NEXO_CACHE_DIR', str(Path(__file__).resolve().parent.parent / '.cache')),
    }
}

# --- Límite de intentos de ingreso (core/limite_ingreso.py) ---
AUTHENTICATION_BACKENDS = ['core.limite_ingreso.BackendConLimite', 'django.contrib.auth.backends.ModelBackend']
INGRESOS_CABECERA_IP = 'HTTP_X_REAL_IP'   # la fija nginx (deploy/)
# Compartida entre los workers de gunicorn; en los tests, en memoria
CACHES['ingresos'] = {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'ingresos'} if 'test' in sys.argv else {
    'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache',
    'LOCATION': os.path.join(CACHES['default']['LOCATION'], 'ingresos'),
    'OPTIONS': {'MAX_ENTRIES': 20000},
}


# ==========================================
# MIDDLEWARE
# ==========================================

MIDDLEWARE = [
    'django_tenants.middleware.main.TenantMainMiddleware', # <-- Obligatorio primero para tenants
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'core.roles.RolMiddleware',  # qué pantallas abre cada rol
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'corex_agent.middleware.TenantSuspendidoMiddleware',  # corralones suspendidos desde el Hub
]

ROOT_URLCONF = 'NexoRetail.urls'
# Dominio público (sin corralón): API del Hub y redirección a la landing
PUBLIC_SCHEMA_URLCONF = 'NexoRetail.urls_public'

# Router necesario para django-tenants
DATABASE_ROUTERS = (
    'django_tenants.routers.TenantSyncRouter',
)


TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'construccion.context_processors.nexo',
            ],
        },
    },
]

WSGI_APPLICATION = 'NexoRetail.wsgi.application'


# ==========================================
# DATABASE (DATABASE_URL o DB_* del .env)
# ==========================================

# Configuración base (Local con Docker)
DATABASES = {
    'default': {
        'ENGINE': 'django_tenants.postgresql_backend',
        # Valores por defecto = docker-compose.yml (desarrollo local).
        # En producción se pisan con DATABASE_URL o DB_* en el .env.
        'NAME': os.getenv('DB_NAME', 'constructora_db'),
        'USER': os.getenv('DB_USER', 'postgres'),
        'PASSWORD': os.getenv('DB_PASSWORD', 'postgrespassword'),
        'HOST': os.getenv('DB_HOST', '127.0.0.1'),
        'PORT': os.getenv('DB_PORT', '5432'),
    }
}

if os.getenv('DATABASE_URL'):
    DATABASES['default'].update(dj_database_url.parse(
        os.environ['DATABASE_URL'], engine='django_tenants.postgresql_backend', conn_max_age=600))

# ==========================================
# PASSWORD VALIDATION
# ==========================================

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# ==========================================
# INTERNATIONALIZATION
# ==========================================

LANGUAGE_CODE = 'es-ar'
TIME_ZONE = 'America/Argentina/Buenos_Aires'

USE_I18N = True
USE_TZ = True


# ==========================================
# STATIC FILES
# ==========================================

STATIC_URL = '/static/'

STATIC_ROOT = BASE_DIR / 'staticfiles'

STATICFILES_DIRS = [
    BASE_DIR / 'static',
]

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Logs a la consola: los toma journald (journalctl -u corexit-retail)
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'simple': {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'}},
    'handlers': {'console': {'class': 'logging.StreamHandler', 'formatter': 'simple'}},
    'root': {'handlers': ['console'], 'level': os.getenv('LOG_LEVEL', 'INFO')},
    'loggers': {'django.request': {'handlers': ['console'], 'level': 'ERROR', 'propagate': False}},
}

# ==========================================
# LOGIN
# ==========================================

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'


# ==========================================
# HUB DE COREX (ver customers/corex.py)
# ==========================================

COREX_SERVICIO = 'nexoretail'
COREX_VERSION = '2.0'
COREX_AGENT_TOKEN = os.getenv('COREX_AGENT_TOKEN', '')            # = "API token" del servicio en el Hub
COREX_HUB_URL = os.getenv('COREX_HUB_URL', 'https://corexit.tech')
COREX_HUB_INGEST_TOKEN = os.getenv('COREX_HUB_INGEST_TOKEN', '')  # lo muestra corex_setup en el Hub
# Opiniones de los usuarios → Hub (corex_opiniones.py)
COREX_OPINIONES_IDENTIDAD = 'customers.corex.opinante'
COREX_TENANT_NAME_FIELD = 'nombre'
COREX_TENANT_FACTORY = 'customers.corex.crear_tenant'
COREX_ADMIN_FACTORY = 'customers.corex.crear_admin'
COREX_ON_ESTADO = 'customers.corex.al_cambiar_estado'
COREX_METRICS_COLLECTOR = 'customers.corex.recolectar'
COREX_SCHEMAS_DEMO = ['rtldemo']  # corralón de demostración (seed_demo): no se reporta al Hub

# Los corralones viven en rtl<nombre>.corexit.tech (lo atiende Nginx)
# Factura electrónica: APIServiceARCA. La clave es la API_KEY_NEXORETAIL de ese servicio.
ARCA_API_URL = os.getenv('ARCA_API_URL', 'https://apiarca.corexit.tech/api/v1/billing/emitir/')
ARCA_API_KEY = os.getenv('ARCA_API_KEY', '')

NEXO_TENANT_PREFIX = os.getenv('NEXO_TENANT_PREFIX', 'rtl')
NEXO_TENANT_DOMAIN_BASE = os.getenv('NEXO_TENANT_DOMAIN_BASE', 'corexit.tech')
NEXO_LANDING_URL = os.getenv('NEXO_LANDING_URL', 'https://corexit.tech/nexoretail/')

# Email (invitación al administrador de cada corralón). Sin EMAIL_HOST no se manda mail: el link vuelve
# al Hub para pasarlo a mano. Probar con: python manage.py probar_email tu@mail.com
from core.correo_config import configuracion as _correo  # noqa: E402


def _env_bool(nombre, defecto=False):
    valor = os.getenv(nombre, '').strip().lower()
    return valor in ('1', 'true', 'yes', 'si', 'sí') if valor else defecto


globals().update(_correo(os.getenv, _env_bool, 'Nexo Retail', 'no-responder@corexit.tech', 'core.correo_saliente'))

# Tests: corren dentro del schema de un corralón de prueba (ver NexoRetail/test_runner.py)
TEST_RUNNER = 'NexoRetail.test_runner.NexoTestRunner'
