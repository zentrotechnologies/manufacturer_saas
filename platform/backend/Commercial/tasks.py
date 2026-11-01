from celery import shared_task
from .emailing import drain
@shared_task(name='Commercial.tasks.send_quotations',ignore_result=True)
def send_quotations():
    return drain()
