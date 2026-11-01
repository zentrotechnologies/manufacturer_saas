"""Load the single local configuration without exporting maintenance credentials."""
import os

import environ


MAINTENANCE_KEYS = frozenset({'DATABASE_ADMIN_USER', 'DATABASE_ADMIN_PASSWORD'})


def load_environment(path, *, maintenance=False):
    # A private mapping keeps administrative credentials out of web/worker
    # process environments. Explicit process configuration always takes priority.
    class LocalEnvironment(environ.Env):
        ENVIRON = {}

    LocalEnvironment.read_env(path, overwrite=False)
    for key, value in LocalEnvironment.ENVIRON.items():
        if maintenance or key not in MAINTENANCE_KEYS:
            os.environ.setdefault(key, value)
