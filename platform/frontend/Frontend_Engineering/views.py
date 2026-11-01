from pathlib import Path
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse


@login_required
def workspace(request):
    return FileResponse(open(Path(settings.BASE_DIR)/'templates/Engineering/workspace.html','rb'),content_type='text/html')
