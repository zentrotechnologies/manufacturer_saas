"""Explicit HTTPS production profile; never use local pilot defaults."""
import os
from .settings import *
from .deployment import production_values

globals().update(production_values(os.environ, BASE_DIR))
