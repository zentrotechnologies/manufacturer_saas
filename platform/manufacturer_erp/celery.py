import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE','manufacturer_erp.production_settings')
app=Celery('manufacturer_erp')
app.config_from_object('django.conf:settings',namespace='CELERY')
app.autodiscover_tasks()
