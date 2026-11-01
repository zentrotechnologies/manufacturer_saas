from django.test import SimpleTestCase
from core.test_runner import PlatformTestRunner


def test_ids(suite):
    for item in suite:
        if hasattr(item, 'countTestCases') and not hasattr(item, 'id'):
            yield from test_ids(item)
        else:
            yield item.id()


class PlatformTestDiscoveryTests(SimpleTestCase):
    def test_default_discovery_includes_all_enabled_business_apps_once(self):
        suite = PlatformTestRunner(verbosity=0).build_suite()
        ids = list(test_ids(suite))
        self.assertEqual(len(ids), len(set(ids)), 'Default discovery must not duplicate tests.')
        modules = {name.split('.')[0] for name in ids}
        self.assertTrue({'core', 'Commercial', 'ManufacturingMasters', 'ManufacturingEngineering',
                         'ManufacturingSupply', 'ManufacturingProduction', 'ManufacturingFulfilment',
                         'PlatformAccess', 'Identity', 'People', 'EmployeeRequests', 'Notifications',
                         'ManufacturingReports', 'Attendance', 'Accounting'}.issubset(modules))
        self.assertFalse({'User', 'Sales', 'Purchase', 'Production', 'Masters', 'inventory'} & modules)

    def test_focused_selection_stays_focused_and_empty_selection_fails(self):
        suite = PlatformTestRunner(verbosity=0).build_suite(['core.test_login_destination.LoginDestinationTests'])
        ids = list(test_ids(suite))
        self.assertEqual(len(ids), 2)
        self.assertTrue(all(name.startswith('core.test_login_destination.LoginDestinationTests.') for name in ids))
        with self.assertRaisesRegex(RuntimeError, 'No tests matched'):
            PlatformTestRunner(verbosity=0).build_suite(['Frontend_Core'])
