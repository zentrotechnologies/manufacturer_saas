"""Explicit settings for migrations/tests; never use these to run the web server."""
from copy import deepcopy
from .environment import load_environment
from .settings import *

load_environment(BASE_DIR / '.env', maintenance=True)
DATABASES = deepcopy(DATABASES)
DATABASES['default']['USER'] = os.environ['DATABASE_ADMIN_USER']
DATABASES['default']['PASSWORD'] = os.environ['DATABASE_ADMIN_PASSWORD']
