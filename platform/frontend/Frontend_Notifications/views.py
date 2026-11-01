from pathlib import Path
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import ensure_csrf_cookie
from django.http import FileResponse

@login_required
@ensure_csrf_cookie
def workspace(request):
    return FileResponse(open(Path(settings.BASE_DIR)/'templates/Notifications/notifications.html','rb'),content_type='text/html')
