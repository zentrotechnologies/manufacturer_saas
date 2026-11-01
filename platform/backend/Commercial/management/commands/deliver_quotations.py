from django.core.management.base import BaseCommand,CommandError
from django.conf import settings
from Commercial.emailing import drain,mode
class Command(BaseCommand):
    help='Drain explicitly enabled local-test quotation emails; production uses Celery.'
    def handle(self,*args,**kwargs):
        if not settings.DEBUG or mode()!='local_test':raise CommandError('This command is restricted to configured local-test email delivery.')
        self.stdout.write(str(drain()))
