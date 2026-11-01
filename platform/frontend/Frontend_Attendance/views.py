from pathlib import Path
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import ensure_csrf_cookie
from django.http import FileResponse

@login_required
@ensure_csrf_cookie
def workplaces(request):
    return FileResponse(open(Path(settings.BASE_DIR)/'templates/Attendance/workplaces.html','rb'),content_type='text/html')

@login_required
@ensure_csrf_cookie
def attendance(request):
    return FileResponse(open(Path(settings.BASE_DIR)/'templates/Attendance/attendance.html','rb'),content_type='text/html')
