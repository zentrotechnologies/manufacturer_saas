from django.apps import AppConfig


class IdentityConfig(AppConfig):
    name='Identity'
    default_auto_field='django.db.models.BigAutoField'
    def ready(self):
        from . import signals
