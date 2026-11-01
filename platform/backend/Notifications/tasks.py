from celery import shared_task
from .worker import drain

@shared_task(name='Notifications.tasks.drain_outbox',ignore_result=True)
def drain_outbox():
    # Only the durable queue holds recipients/content; no PII enters Redis.
    return drain()
