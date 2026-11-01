from django.conf import settings
from django.db import models


class ExportEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    report=models.CharField(max_length=30)
    filters=models.JSONField(default=dict)
    row_count=models.PositiveIntegerField()
    sha256=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=['-id']
        constraints=[models.CheckConstraint(check=models.Q(row_count__lte=10000),name='reports_export_rows')]
