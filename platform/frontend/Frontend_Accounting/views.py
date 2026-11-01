from pathlib import Path
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import ensure_csrf_cookie
from django.http import FileResponse

@login_required
@ensure_csrf_cookie
def configuration(request):
    return FileResponse(open(Path(settings.BASE_DIR)/'templates/Accounting/configuration.html','rb'),content_type='text/html')


@login_required
@ensure_csrf_cookie
def journals(request):
    return FileResponse(open(Path(settings.BASE_DIR)/'templates/Accounting/journals.html','rb'),content_type='text/html')


@login_required
@ensure_csrf_cookie
def journal_print(request):
    response=FileResponse(open(Path(settings.BASE_DIR)/'templates/Accounting/journal_print.html','rb'),content_type='text/html')
    response['Cache-Control']='private, no-store'
    return response


@login_required
@ensure_csrf_cookie
def reviews(request):
    response=FileResponse(open(Path(settings.BASE_DIR)/'templates/Accounting/reviews.html','rb'),content_type='text/html')
    response['Cache-Control']='private, no-store'
    return response


@login_required
@ensure_csrf_cookie
def ledger(request):
    response=FileResponse(open(Path(settings.BASE_DIR)/'templates/Accounting/ledger.html','rb'),content_type='text/html')
    response['Cache-Control']='private, no-store'
    return response


@login_required
@ensure_csrf_cookie
def posting(request):
    response=FileResponse(open(Path(settings.BASE_DIR)/'templates/Accounting/posting.html','rb'),content_type='text/html')
    response['Cache-Control']='private, no-store'
    return response
