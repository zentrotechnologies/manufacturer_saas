"""Allow login return navigation only to existing frontend pages."""
from urllib.parse import urlsplit
from django.urls import resolve, Resolver404


def login_destination(value, fallback='/'):
    if not isinstance(value, str) or not value or len(value) > 2048:
        return fallback
    if not value.startswith('/') or value.startswith('//') or '\\' in value:
        return fallback
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        return fallback
    try:
        parsed = urlsplit(value)
        if parsed.scheme or parsed.netloc or '%' in parsed.path or any(part in ['.', '..'] for part in parsed.path.split('/')):
            return fallback
        match = resolve(parsed.path)
    except (ValueError, Resolver404):
        return fallback
    if not match.func.__module__.startswith('Frontend_') or match.func.__name__ == 'login':
        return fallback
    return value
