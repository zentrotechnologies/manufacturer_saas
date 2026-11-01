from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from Notifications.worker import drain

class Command(BaseCommand):
    help='Process one bounded durable notification batch. Email stays disabled unless configured.'
    def add_arguments(self,parser):
        parser.add_argument('--limit',type=int,default=50)
        parser.add_argument('--local-test',action='store_true',help='DEBUG-only file delivery; never sends external email.')
    def handle(self,*args,**options):
        if not 1<=options['limit']<=100:raise CommandError('Limit must be between 1 and 100.')
        if options['local_test']:
            if not settings.DEBUG:raise CommandError('Local test delivery requires DJANGO_DEBUG=1.')
            from django.test.utils import override_settings
            with override_settings(NOTIFICATION_EMAIL_ENABLED=True,EMAIL_BACKEND='django.core.mail.backends.filebased.EmailBackend'):
                result=drain(options['limit'])
        else:result=drain(options['limit'])
        self.stdout.write(f"Mode: {result['mode']}; processed: {result['processed']}. No addresses or message contents are printed.")
