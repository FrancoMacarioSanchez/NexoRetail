"""
Django settings for NexoRetail project.
Configurado para desarrollo local y producción en Render con Multi-Tenancy.
"""

import os
from pathlib import Path
from dotenv import load_dotenv
import dj_database_url

# Cargar variables de entorno desde el archivo .env (solo aplica en local)
load_dotenv()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv('SECRET_KEY')

# Jarvis: asistente común de los sistemas CoreX (servicio en el VPS). La clave de Gemini vive allá.
JARVIS_URL = os.getenv('JARVIS_URL', 'http://127.0.0.1:8006')          # servidor a servidor
JARVIS_API_KEY = os.getenv('JARVIS_API_KEY', 'clave-dev-nexo')
JARVIS_PUBLIC_URL = os.getenv('JARVIS_PUBLIC_URL', '')                  # de dónde el navegador baja el avatar; vacío = sin avatar

# SECURITY WARNING: don't run with debug turned on in production!
# Si DEBUG en el .env es "True", será verdadero, de lo contrario será False.
DEBUG = os.getenv('DEBUG', 'False').lower() == 'true'

ALLOWED_HOSTS = ['*']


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
    'productos',  # Inventario, Proveedores, Compras
    'sales',     # Ventas, Presupuestos, Clientes, Envíos
    'core',      # Empleados, Permisos, Informes
    'construccion',  # Previsualizador de obra y cálculo de materiales
    'informes',      # Informes de gestión
]

INSTALLED_APPS = list(SHARED_APPS) + [
    app for app in TENANT_APPS if app not in SHARED_APPS
]

INSTALLED_APPS.append('rest_framework')
INSTALLED_APPS.append('django.contrib.humanize')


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
# DATABASE (Conexión dinámica Local/Render)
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

db_from_env = dj_database_url.config(
    default=os.getenv('DATABASE_URL'),
    engine='django_tenants.postgresql_backend',
    conn_max_age=600
)

if db_from_env:
    DATABASES['default'].update(db_from_env)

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
COREX_TENANT_NAME_FIELD = 'nombre'
COREX_TENANT_FACTORY = 'customers.corex.crear_tenant'
COREX_ADMIN_FACTORY = 'customers.corex.crear_admin'
COREX_ON_ESTADO = 'customers.corex.al_cambiar_estado'
COREX_METRICS_COLLECTOR = 'customers.corex.recolectar'

# Los corralones viven en rtl<nombre>.corexit.tech (lo atiende Nginx)
NEXO_TENANT_PREFIX = os.getenv('NEXO_TENANT_PREFIX', 'rtl')
NEXO_TENANT_DOMAIN_BASE = os.getenv('NEXO_TENANT_DOMAIN_BASE', 'corexit.tech')
NEXO_LANDING_URL = os.getenv('NEXO_LANDING_URL', 'https://corexit.tech/nexoretail/')

# Email (invitación al administrador de cada corralón nuevo). Sin EMAIL_HOST
# el link de invitación queda en la respuesta al Hub y no se manda mail.
EMAIL_HOST = os.getenv('EMAIL_HOST', '')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True').lower() == 'true'
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'Nexo Retail <no-reply@corexit.tech>')
