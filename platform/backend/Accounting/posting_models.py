from django.conf import settings
from django.db import models


class PostingPolicy(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.OneToOneField('Accounting.Book',on_delete=models.PROTECT,related_name='posting_policy')
    active=models.BooleanField(default=False)
    posting_memberships=models.JSONField()
    reversal_memberships=models.JSONField()
    allow_contributors=models.BooleanField()
    allow_reviewers=models.BooleanField()
    allow_original_poster_reverse=models.BooleanField()
    version=models.PositiveIntegerField(default=0)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['id','manufacturer','book'],name='accounting_posting_policy_tenant')]


class PostingPolicyEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey('Accounting.Book',on_delete=models.PROTECT,related_name='+')
    policy=models.ForeignKey(PostingPolicy,on_delete=models.PROTECT,related_name='events')
    version=models.PositiveIntegerField()
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reason=models.TextField()
    snapshot=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['policy','version'],name='accounting_posting_policy_revision'),
            models.UniqueConstraint(fields=['id','manufacturer','book'],name='accounting_posting_event_tenant')]
