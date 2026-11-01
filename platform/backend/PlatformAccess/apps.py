from django.apps import AppConfig


class PlatformAccessConfig(AppConfig):
    default_auto_field='django.db.models.BigAutoField'
    name='PlatformAccess'
    def ready(self):
        from . import signals
