"""Frontend routes serve the custom HTML; data is loaded by AJAX from backend APIs."""
from pathlib import Path
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse
from django.views.decorators.csrf import ensure_csrf_cookie


@ensure_csrf_cookie
def login(request, tenant=None):
    return FileResponse(open(Path(settings.BASE_DIR) / 'templates/Authentication/platform_login.html', 'rb'), content_type='text/html')


@login_required
@ensure_csrf_cookie
def dashboard(request):
    return FileResponse(open(Path(settings.BASE_DIR) / 'templates/Dashboard/platform_workspace.html', 'rb'), content_type='text/html')


@login_required
@ensure_csrf_cookie
def permissions(request):
    response = FileResponse(open(Path(settings.BASE_DIR) / 'templates/core/permissions.html', 'rb'), content_type='text/html')
    response['Cache-Control'] = 'private, no-store'
    return response
