import uuid
from django.conf import settings
from django.db import models


class Contact(models.Model):
    user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='identity_contact')
    mobile=models.CharField(max_length=16,blank=True,default='')
    class Meta:
        constraints=[models.UniqueConstraint(fields=['mobile'],condition=~models.Q(mobile=''),name='identity_unique_mobile'),
            models.CheckConstraint(check=models.Q(mobile='')|models.Q(mobile__regex=r'^\+[1-9][0-9]{7,14}$'),name='identity_mobile_format')]


class Identifier(models.Model):
    key=models.CharField(max_length=254,primary_key=True)
    user=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='+')


class Challenge(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    user=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.PROTECT,related_name='+')
    identifier_hash=models.CharField(max_length=64)
    browser_hash=models.CharField(max_length=64)
    credential_hash=models.CharField(max_length=64)
    purpose=models.CharField(max_length=12,choices=[('login','Email sign-in'),('recovery','Password recovery')])
    manufacturer=models.ForeignKey('core.Manufacturer',null=True,on_delete=models.PROTECT,related_name='+')
    code_hash=models.CharField(max_length=256)
    expires_at=models.DateTimeField()
    attempts=models.PositiveSmallIntegerField(default=0)
    consumed_at=models.DateTimeField(null=True)
    delivered=models.BooleanField(default=False)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        indexes=[models.Index(fields=['identifier_hash','purpose','created_at'])]
        constraints=[models.CheckConstraint(check=models.Q(purpose__in=['login','recovery'],attempts__lte=5),name='identity_challenge_values')]


class RateBucket(models.Model):
    key=models.CharField(max_length=64,primary_key=True)
    window_start=models.DateTimeField()
    count=models.PositiveIntegerField(default=0)
    last_at=models.DateTimeField(null=True)


class Event(models.Model):
    user=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.PROTECT,related_name='+')
    manufacturer=models.ForeignKey('core.Manufacturer',null=True,on_delete=models.PROTECT,related_name='+')
    challenge=models.ForeignKey(Challenge,null=True,on_delete=models.PROTECT,related_name='+')
    action=models.CharField(max_length=40)
    purpose=models.CharField(max_length=12)
    identifier_hash=models.CharField(max_length=64)
    source_hash=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        indexes=[models.Index(fields=['user','created_at'])]
