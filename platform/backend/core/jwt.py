"""JWT API authentication with expiry, revocation and one active login per user."""
import uuid
from datetime import datetime, timedelta, timezone
import jwt
from django.conf import settings
from rest_framework.authentication import BaseAuthentication, SessionAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from .models import AccountSession


def issue_token(user):
    identifier = uuid.uuid4()
    # A stable unique row per user makes a new login replace the previous login.
    AccountSession.objects.update_or_create(user=user, defaults={'identifier': identifier, 'revoked': False})
    now = datetime.now(timezone.utc)
    return jwt.encode({'sub': str(user.pk), 'jti': str(identifier), 'iat': now,
        'exp': now + timedelta(seconds=settings.JWT_ACCESS_SECONDS),
        'iss': 'zentro-manufacturing', 'aud': 'manufacturing-api'},
        settings.SECRET_KEY, algorithm='HS256')


def resolve_token(token):
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=['HS256'],
            audience='manufacturing-api', issuer='zentro-manufacturing',
            options={'require': ['exp', 'iat', 'sub', 'jti']})
        session = AccountSession.objects.select_related('user').get(
            user_id=int(payload['sub']), identifier=uuid.UUID(payload['jti']), revoked=False,
            user__is_active=True)
    except (jwt.InvalidTokenError, AccountSession.DoesNotExist, ValueError, TypeError, KeyError):
        raise AuthenticationFailed('Login expired or revoked. Sign in again.')
    from PlatformAccess.access import user_allowed
    if not user_allowed(session.user):
        raise AuthenticationFailed('Manufacturer access is unavailable. Contact your administrator.')
    return session.user, session


class userJWTAuthentication(BaseAuthentication):
    def authenticate(self, request):
        header = get_authorization_header(request).split()
        if header:
            if len(header) != 2 or header[0].lower() != b'bearer':
                raise AuthenticationFailed('Use Authorization: Bearer <token>.')
            try:
                token = header[1].decode('utf-8')
            except UnicodeDecodeError:
                raise AuthenticationFailed('Invalid token encoding.')
        else:
            token = request.COOKIES.get(settings.JWT_COOKIE_NAME)
            if not token:
                return None
            # Cookie transport requires CSRF protection for every unsafe request.
            SessionAuthentication().enforce_csrf(request)
        return resolve_token(token)

    def authenticate_header(self, request):
        return 'Bearer'
