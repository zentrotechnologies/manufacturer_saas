"""Safe development baseline. Legacy ERP routes remain disabled pending refactoring."""
import os
import sys
from tempfile import gettempdir
from pathlib import Path
from .environment import load_environment

BASE_DIR = Path(__file__).resolve().parent.parent
load_environment(BASE_DIR / '.env')
sys.path.extend([str(BASE_DIR / 'backend'), str(BASE_DIR / 'frontend')])
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'local-development-only-do-not-deploy')
# Serve development assets with runserver; WSGI/ASGI retain DEBUG=False.
# An explicit DJANGO_DEBUG value always takes precedence.
DEBUG = os.environ.get('DJANGO_DEBUG', '1' if 'runserver' in sys.argv else '0') == '1'
ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1,testserver').split(',')
TEST_RUNNER = 'core.test_runner.PlatformTestRunner'
INSTALLED_APPS = [
    'django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes',
    'django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles',
    'rest_framework', 'core', 'Frontend_Core', 'Commercial', 'Frontend_Commercial', 'ManufacturingMasters', 'Frontend_ManufacturingMasters',
    'ManufacturingEngineering', 'Frontend_Engineering',
    'ManufacturingSupply', 'Frontend_Supply',
    'ManufacturingProduction', 'Frontend_Production',
    'ManufacturingFulfilment', 'Frontend_Fulfilment',
    'PlatformAccess', 'Frontend_Access',
    'Identity', 'Frontend_Identity', 'People', 'Frontend_People',
    'EmployeeRequests', 'Frontend_Requests',
    'Notifications', 'Frontend_Notifications',
    'ManufacturingReports', 'Frontend_Reports',
    'Attendance', 'Frontend_Attendance',
    'Accounting', 'Frontend_Accounting',
]
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'core.proxy.TrustedProxyClientIPMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'core.middleware.TenantTransactionMiddleware',
    'core.middleware.JWTUserMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'manufacturer_erp.urls'
TEMPLATES = [{'BACKEND': 'django.template.backends.django.DjangoTemplates',
              'DIRS': [BASE_DIR / 'templates'], 'APP_DIRS': True,
              'OPTIONS': {'context_processors': [
                  'django.template.context_processors.request',
                  'django.contrib.auth.context_processors.auth',
                  'django.contrib.messages.context_processors.messages']}}]
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / 'development.sqlite3'}}
if os.environ.get('DATABASE_NAME'):
    DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ['DATABASE_NAME'], 'USER': os.environ['DATABASE_USER'],
        'PASSWORD': os.environ['DATABASE_PASSWORD'],
        'HOST': os.environ.get('DATABASE_HOST', 'localhost'),
        'PORT': os.environ.get('DATABASE_PORT', '5432')}}
REST_FRAMEWORK = {'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated', 'core.permissions.ModulePermission'],
                  'DEFAULT_RENDERER_CLASSES': ['core.renderers.ERPJSONRenderer'],
                  'DEFAULT_AUTHENTICATION_CLASSES': ['core.jwt.userJWTAuthentication']}
JWT_COOKIE_NAME = 'zentro_access'
JWT_ACCESS_SECONDS = 3600
JWT_COOKIE_SECURE = not DEBUG
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_TZ = True
STATIC_URL = '/static/'
MEDIA_ROOT = BASE_DIR / 'media'
STATICFILES_DIRS = [BASE_DIR / 'static']
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
EMAIL_BACKEND = os.environ.get('EMAIL_BACKEND', 'django.core.mail.backends.filebased.EmailBackend')
EMAIL_FILE_PATH = Path(gettempdir()) / 'zentro_manufacturing_email'
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'no-reply@localhost')
EMAIL_HOST = os.environ.get('EMAIL_HOST', '')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.environ.get('EMAIL_USE_TLS', '1') == '1'
EMAIL_USE_SSL = os.environ.get('EMAIL_USE_SSL', '0') == '1'
EMAIL_TIMEOUT = 10
IDENTITY_EMAIL_ENABLED = os.environ.get('IDENTITY_EMAIL_ENABLED', '0') == '1'
IDENTITY_COOKIE_NAME = 'zentro_identity_browser'
ALLOW_LOCAL_PILOT_ACCESS = os.environ.get('ALLOW_LOCAL_PILOT_ACCESS', '1') == '1'
NOTIFICATION_EMAIL_ENABLED = os.environ.get('NOTIFICATION_EMAIL_ENABLED','0') == '1'
CELERY_BROKER_URL = os.environ.get('CELERY_BROKER_URL','redis://127.0.0.1:6379/0')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_DEFAULT_QUEUE = 'manufacturer_notifications'
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_BROKER_TRANSPORT_OPTIONS = {'visibility_timeout':300}
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_TASK_TIME_LIMIT = 120
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULE = {'notification-outbox':{'task':'Notifications.tasks.drain_outbox','schedule':30.0}}
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
X_FRAME_OPTIONS = 'DENY'

# Enabled only by the explicit protected-proxy production profile.
TRUST_PROXY_CLIENT_IP = False

QUOTATION_EMAIL_ENABLED = os.environ.get('QUOTATION_EMAIL_ENABLED','0') == '1'
CELERY_BEAT_SCHEDULE['quotation-outbox'] = {'task':'Commercial.tasks.send_quotations','schedule':30.0}
