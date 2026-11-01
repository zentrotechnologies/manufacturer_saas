from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand,CommandError
from manufacturer_erp.ubuntu_bundle import render_bundle


class Command(BaseCommand):
    help='Render a new Ubuntu deployment review directory; never install services or publish.'
    requires_system_checks=[]

    def add_arguments(self,parser):
        for name in ['domain','app-root','static-root','media-root','app-user','backup-user','backup-time','output']:
            parser.add_argument('--'+name,required=True)

    def handle(self,**options):
        try:
            files=render_bundle(settings.BASE_DIR,**{key:options[key] for key in ['domain','app_root','static_root','media_root','app_user','backup_user','backup_time']})
        except ValueError as error:raise CommandError(str(error)) from None
        output=Path(options['output']).absolute()
        if output.exists() or output.is_symlink():raise CommandError('Choose a new output directory; existing files are never overwritten.')
        if not output.parent.is_dir():raise CommandError('The output parent must already exist.')
        try:
            output.mkdir(mode=0o700)
            for name,content in files.items():
                with (output/name).open('x',encoding='utf-8',newline='\n') as target:target.write(content)
        except OSError:raise CommandError('Cannot write the review bundle. Inspect the new directory; nothing was installed.') from None
        self.stdout.write('Review bundle created. No service, schedule, certificate, account or deployment was installed.')
