from django.conf import settings
from django.db import models


class ReviewPolicy(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.OneToOneField('Accounting.Book',on_delete=models.PROTECT,related_name='review_policy')
    active=models.BooleanField(default=False)
    mode=models.CharField(max_length=3,choices=[('any','Any assigned reviewer'),('all','All assigned reviewers')])
    allow_contributors=models.BooleanField()
    reviewer_memberships=models.JSONField()
    version=models.PositiveIntegerField(default=0)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['id','manufacturer','book'],name='accounting_review_policy_tenant'),
            models.CheckConstraint(condition=models.Q(mode__in=['any','all']),name='accounting_review_policy_mode')]


class ReviewPolicyEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey('Accounting.Book',on_delete=models.PROTECT,related_name='+')
    policy=models.ForeignKey(ReviewPolicy,on_delete=models.PROTECT,related_name='events')
    version=models.PositiveIntegerField()
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reason=models.TextField()
    snapshot=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['policy','version'],name='accounting_review_policy_revision'),
            models.UniqueConstraint(fields=['id','manufacturer','book'],name='accounting_review_policy_event_tenant')]


class JournalReview(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey('Accounting.Book',on_delete=models.PROTECT,related_name='+')
    journal=models.ForeignKey('Accounting.Journal',on_delete=models.PROTECT,related_name='reviews')
    journal_version=models.PositiveIntegerField()
    policy_event=models.ForeignKey(ReviewPolicyEvent,on_delete=models.PROTECT,related_name='+')
    source_snapshot=models.JSONField()
    votes=models.JSONField(default=list)
    status=models.CharField(max_length=10,default='pending')
    version=models.PositiveIntegerField(default=0)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['id','manufacturer','book'],name='accounting_review_tenant'),
            models.UniqueConstraint(fields=['journal'],condition=models.Q(status__in=['pending','approved']),name='accounting_review_one_live'),
            models.UniqueConstraint(fields=['journal','journal_version','policy_event'],name='accounting_review_source_once'),
            models.CheckConstraint(condition=models.Q(status__in=['pending','approved','rejected','withdrawn']),name='accounting_review_state')]


class JournalReviewEvent(models.Model):
    manufacturer=models.ForeignKey('core.Manufacturer',on_delete=models.PROTECT,related_name='+')
    book=models.ForeignKey('Accounting.Book',on_delete=models.PROTECT,related_name='+')
    review=models.ForeignKey(JournalReview,on_delete=models.PROTECT,related_name='events')
    version=models.PositiveIntegerField()
    action=models.CharField(max_length=8)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')
    reason=models.TextField()
    client_request_id=models.UUIDField()
    request_hash=models.CharField(max_length=64)
    snapshot=models.JSONField()
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['review','version'],name='accounting_review_event_revision'),
            models.UniqueConstraint(fields=['manufacturer','client_request_id'],name='accounting_review_request_once'),
            models.UniqueConstraint(fields=['review','actor'],condition=models.Q(action__in=['approve','reject']),name='accounting_review_vote_once'),
            models.CheckConstraint(condition=models.Q(action__in=['submit','approve','reject','withdraw']),name='accounting_review_action')]
