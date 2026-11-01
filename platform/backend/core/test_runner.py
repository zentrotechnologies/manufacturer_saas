"""Discover enabled local apps in the split backend/frontend project layout."""
from pathlib import Path
from django.apps import apps
from django.conf import settings
from django.test.runner import DiscoverRunner


class PlatformTestRunner(DiscoverRunner):
    def build_suite(self, test_labels=None, **kwargs):
        if not test_labels:
            roots = [(Path(settings.BASE_DIR) / folder).resolve() for folder in ('backend', 'frontend')]
            test_labels = [config.name for config in apps.get_app_configs()
                           if any(Path(config.path).resolve().is_relative_to(root) for root in roots)]
            if not test_labels:
                raise RuntimeError('No enabled local application packages were found for testing.')
        suite = super().build_suite(test_labels, **kwargs)
        if suite.countTestCases() == 0:
            raise RuntimeError('No tests matched this selection. Check app labels, test names and tag filters; no verification was performed.')
        return suite
