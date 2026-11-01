from pathlib import Path
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse
from django.views.decorators.csrf import ensure_csrf_cookie


@login_required
@ensure_csrf_cookie
def security(request):
    return FileResponse(open(Path(settings.BASE_DIR)/'templates/Authentication/security.html','rb'),content_type='text/html')
