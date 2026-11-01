from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from rest_framework.exceptions import AuthenticationFailed
from .jwt import resolve_token
from django.db import transaction
from .tenancy import set_context
from .private_files import pending_files,discard_private_files


class TenantTransactionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        files=[];token=pending_files.set(files)
        try:
            with transaction.atomic():
                # Transaction-local settings expire on commit/rollback and cannot leak.
                set_context()
                response=self.get_response(request)
                if response.status_code>=400 and not (getattr(request,'_persist_auth_failure',False)
                        and response.status_code in (400,429,503)):
                    transaction.set_rollback(True)
                rolled_back=transaction.get_rollback()
            if rolled_back:discard_private_files(files)
            return response
        except BaseException:
            discard_private_files(files)
            raise
        finally:pending_files.reset(token)


class JWTUserMiddleware:
    """Authenticate frontend page requests with the same JWT as the AJAX APIs.

    Django's maintenance admin retains its separate session authentication.
    API authentication and CSRF are enforced by the DRF authentication class.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith('/admin/'):
            request.user = AnonymousUser()
            token = request.COOKIES.get(settings.JWT_COOKIE_NAME)
            if token:
                try:
                    request.user, request.jwt_session = resolve_token(token)
                except AuthenticationFailed:
                    pass
        return self.get_response(request)
