from django.contrib.staticfiles.storage import StaticFilesStorage


class ProductionStaticStorage(StaticFilesStorage):
    """Public assets are readable by Nginx; private uploads retain 0600/0700."""
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('file_permissions_mode', 0o644)
        kwargs.setdefault('directory_permissions_mode', 0o755)
        super().__init__(*args, **kwargs)
