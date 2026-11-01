"""Resolve file columns from applied migrations, including pre-migration backups."""
from django.db.migrations.loader import MigrationLoader
from django.db.models import FileField


def applied_file_columns(applied):
    loader=MigrationLoader(None)
    applied=set(applied);known=applied.intersection(loader.graph.nodes)
    historical=loader.project_state(nodes=sorted(known)).apps
    columns=sorted({(model._meta.db_table,field.column) for model in historical.get_models()
        for field in model._meta.local_fields if isinstance(field,FileField)})
    pending=sorted(set(loader.graph.nodes)-applied)
    return columns,pending
