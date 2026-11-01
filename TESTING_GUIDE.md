# Running application checks

Use the active platform virtual environment from the platform directory. The normal complete test command is:

```powershell
python manage.py test --settings=manufacturer_erp.maintenance_settings --noinput
```

Maintenance settings require the private local maintenance database configuration. Never use maintenance settings for the web server or workers. Tests create and remove a separate Django test database; do not point a test configuration at a database containing business data or use an existing business database as the test database.

The project stores installed local apps under backend and frontend rather than the project root. PlatformTestRunner discovers enabled local app packages automatically when no labels are supplied. It excludes disabled legacy ERP packages and third-party packages from default discovery. New enabled local apps are included without maintaining a separate app list. Test names, tags and focused labels still work through Django's normal runner.

A selection with zero tests raises an error instead of reporting successful verification. For example, choosing a frontend package that has no tests fails clearly. This prevents the former default-command result of zero tests from being mistaken for release validation. Focused runs only prove the chosen scope, not the whole application.

Example focused check:

```powershell
python manage.py test core.test_login_destination --settings=manufacturer_erp.maintenance_settings --noinput
```

A full passing test run is necessary but insufficient for production readiness. Restricted PostgreSQL role checks, actual service delivery, fresh-host recovery, browser/mobile testing, concurrency/load coverage and manufacturer pilot acceptance must be assessed separately. Some failure-path tests deliberately log rejected requests or synthetic database failures; read the final exit status and test summary to determine whether the suite passed.

Verified25 October2026: the default no-label command completed360 PostgreSQL tests in102.003s with exit0 and removed its test database. An explicit empty package selection returned exit1 as expected.


Frontend shared-navigation checks require Node in the development/test environment, not in the production request-serving process:

```powershell
node --test helpers/test_auth_navigation.cjs
```

These are six separate JavaScript checks, not included in Django's reported test count. Both suites and browser acceptance have distinct scopes.
