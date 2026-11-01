"""Import platform accounts/configuration into an empty PostgreSQL platform schema."""
from copy import deepcopy
from pathlib import Path
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError
from django.core.management.color import no_style
from django.db import connections, transaction
from core.models import Manufacturer, Membership, Workflow, WorkOrder, OrderEvent, AccountSession


class Command(BaseCommand):
    help = 'Copy local platform data to PostgreSQL without changing legacy ERP tables or copying tokens.'

    def add_arguments(self, parser):
        parser.add_argument('--source', required=True, help='Absolute path of the source SQLite database.')
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        if connections['default'].vendor != 'postgresql':
            raise CommandError('Target must be PostgreSQL. Source SQLite is never modified.')
        source = Path(options['source']).resolve(strict=True)
        alias = 'platform_import_source'
        config = deepcopy(settings.DATABASES['default'])
        config.update(ENGINE='django.db.backends.sqlite3', NAME=source.as_uri() + '?mode=ro',
                      OPTIONS={'uri': True}, CONN_MAX_AGE=0)
        connections.databases[alias] = config
        User = get_user_model()
        owned_models = [User, Group, Manufacturer, Membership, Workflow, WorkOrder, OrderEvent, AccountSession]
        try:
            nonempty = [model._meta.db_table for model in owned_models if model.objects.exists()]
            if nonempty:
                raise CommandError('Target platform tables are not empty: ' + ', '.join(nonempty))
            counts = {model._meta.db_table: model.objects.using(alias).count() for model in owned_models}
            self.stdout.write('Source row counts: ' + str(counts))
            if options['dry_run']:
                self.stdout.write('Dry run complete. No rows imported.')
                return

            def copy_rows(model):
                fields = [field.attname for field in model._meta.concrete_fields]
                for row in model.objects.using(alias).order_by('pk').values(*fields):
                    model.objects.create(**row)
                    automatic = {field.attname: row[field.attname] for field in model._meta.concrete_fields
                        if getattr(field, 'auto_now', False) or getattr(field, 'auto_now_add', False)}
                    if automatic:
                        model.objects.filter(pk=row[model._meta.pk.attname]).update(**automatic)

            def permissions(queryset):
                for permission in queryset.select_related('content_type'):
                    try:
                        yield Permission.objects.get(codename=permission.codename,
                            content_type__app_label=permission.content_type.app_label,
                            content_type__model=permission.content_type.model)
                    except Permission.DoesNotExist:
                        raise CommandError('A source permission has no matching target natural key.')

            with transaction.atomic():
                # Preserve source user IDs/hashes and map permissions by natural key, never numeric IDs.
                for model in [User, Group, Manufacturer, Workflow, Membership, WorkOrder, OrderEvent]:
                    copy_rows(model)
                for group in Group.objects.using(alias).all():
                    Group.objects.get(pk=group.pk).permissions.set(permissions(group.permissions.using(alias).all()))
                for user in User.objects.using(alias).all():
                    target = User.objects.get(pk=user.pk)
                    target.groups.set(list(user.groups.using(alias).values_list('id', flat=True)))
                    target.user_permissions.set(permissions(user.user_permissions.using(alias).all()))
                for model in [User, Group, Manufacturer, Workflow, Membership, WorkOrder, OrderEvent]:
                    if model.objects.count() != counts[model._meta.db_table]:
                        raise CommandError('Import count verification failed for ' + model._meta.label)
                with connections['default'].cursor() as cursor:
                    for statement in connections['default'].ops.sequence_reset_sql(no_style(), owned_models):
                        cursor.execute(statement)
            self.stdout.write(self.style.SUCCESS('Import verified. Password hashes preserved; sessions/tokens not copied.'))
        finally:
            connections[alias].close()
