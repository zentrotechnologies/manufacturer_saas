from django.contrib.auth import get_user_model
from django.db import connection
from django.db.models.signals import pre_save,post_save
from django.dispatch import receiver
from django.db import IntegrityError,transaction
from .models import Contact,Identifier


def keys_for(user,mobile=None):
    if mobile is None:mobile=(Contact.objects.filter(user_id=user.pk).values_list('mobile',flat=True).first() or '') if user.pk else ''
    return {v.strip().lower() for v in [user.username,user.email,mobile] if v.strip()}


def validate_keys(user,mobile=None):
    if not user.username.strip():raise IntegrityError('Username is required.')
    if Identifier.objects.filter(key__in=keys_for(user,mobile)).exclude(user_id=user.pk).exists():
        raise IntegrityError('An account already uses this username, email or mobile.')


def synchronize(user):
    values=keys_for(user)
    Identifier.objects.filter(user=user).exclude(key__in=values).delete()
    for key in values:
        value,created=Identifier.objects.get_or_create(key=key,defaults={'user':user})
        if value.user_id!=user.pk:raise IntegrityError('An account already uses this identity.')


@receiver(pre_save,sender=get_user_model())
def validate_namespace(sender,instance,raw=False,update_fields=None,**kwargs):
    if raw or connection.vendor=='postgresql':return
    target=instance
    if instance.pk and update_fields is not None:
        old=sender.objects.get(pk=instance.pk)
        target=sender(pk=instance.pk,username=instance.username if 'username' in update_fields else old.username,
            email=instance.email if 'email' in update_fields else old.email)
    validate_keys(target)


@receiver(post_save,sender=get_user_model())
def sync_namespace(sender,instance,raw=False,**kwargs):
    if raw or connection.vendor=='postgresql':return
    with transaction.atomic():synchronize(sender.objects.get(pk=instance.pk))


@receiver(pre_save,sender=Contact)
def validate_contact(sender,instance,raw=False,**kwargs):
    if raw or connection.vendor=='postgresql':return
    validate_keys(get_user_model().objects.get(pk=instance.user_id),instance.mobile)
    previous=sender.objects.filter(pk=instance.pk).values_list('mobile',flat=True).first() if instance.pk else None
    instance._identity_mobile_changed=(instance.mobile!='') if previous is None else previous!=instance.mobile


@receiver(post_save,sender=Contact)
def sync_contact(sender,instance,created,raw=False,**kwargs):
    if raw or connection.vendor=='postgresql':return
    with transaction.atomic():synchronize(get_user_model().objects.get(pk=instance.user_id))
    if getattr(instance,'_identity_mobile_changed',False):
        from .services import revoke_user_proofs,event
        from .context import authentication_scope
        revoke_user_proofs([instance.user_id])
        with authentication_scope():event('credentials_changed','contact-update',user=instance.user,purpose='password')


@receiver(pre_save,sender=get_user_model())
def detect_credentials(sender,instance,raw=False,update_fields=None,**kwargs):
    if raw or connection.vendor=='postgresql' or not instance.pk:return
    fields={'password','email','is_active'}
    if update_fields is not None:fields.intersection_update(update_fields)
    old=sender.objects.filter(pk=instance.pk).values(*fields).first() if fields else None
    instance._identity_credentials_changed=bool(old and any(old[f]!=getattr(instance,f) for f in fields))


@receiver(post_save,sender=get_user_model())
def invalidate_credentials(sender,instance,created,raw=False,**kwargs):
    if raw or connection.vendor=='postgresql' or created:return
    changed=getattr(instance,'_identity_credentials_changed',False)
    instance._identity_credentials_changed=False
    if changed:
        from .services import revoke_user_proofs,event
        from .context import authentication_scope
        revoke_user_proofs([instance.pk])
        with authentication_scope():event('credentials_changed','account-update',user=instance,purpose='password')
