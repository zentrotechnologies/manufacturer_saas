import secrets
import re
import math
from email.mime.image import MIMEImage
from email.utils import formataddr
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password,check_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as PasswordError
from django.core.mail import EmailMultiAlternatives
from django.db.models import Q
from django.db.models.functions import Lower,Trim
from django.utils import timezone
from django.utils.crypto import salted_hmac,constant_time_compare
from django.utils.html import escape
from PlatformAccess.access import user_allowed
from core.models import Manufacturer,AccountSession
from core.jwt import issue_token
from .models import Challenge,RateBucket,Event
from .context import authentication_scope

GENERIC_REQUEST='If the account is eligible and has a unique email address, a code has been sent. Check your email or contact your administrator.'
GENERIC_INVALID='This code could not be verified. Check the latest email code, its purpose and expiry, or request a new code.'


def fingerprint(value):
    return salted_hmac('manufacturing.identity',str(value),algorithm='sha256').hexdigest()


def generate_code():
    return f'{secrets.randbelow(1000000):06}'


def credential_hash(user):
    return fingerprint(f'{user.pk}:{user.password}:{user.email.strip().lower()}:{user.is_active}')


def delivery_ready():
    backend=settings.EMAIL_BACKEND
    if settings.DEBUG and backend in ['django.core.mail.backends.filebased.EmailBackend',
            'django.core.mail.backends.locmem.EmailBackend','django.core.mail.backends.console.EmailBackend']:
        return True
    return bool(settings.IDENTITY_EMAIL_ENABLED and backend=='django.core.mail.backends.smtp.EmailBackend'
        and settings.EMAIL_HOST and settings.DEFAULT_FROM_EMAIL and '@localhost' not in settings.DEFAULT_FROM_EMAIL
        and (settings.EMAIL_USE_TLS or settings.EMAIL_USE_SSL)
        and not (settings.EMAIL_USE_TLS and settings.EMAIL_USE_SSL))


def event(action,source,identifier='',challenge=None,user=None,purpose='',manufacturer=None):
    Event.objects.create(action=action,source_hash=fingerprint(source),identifier_hash=identifier,
        user=user,challenge=challenge,purpose=purpose,manufacturer=manufacturer)


def rate(keys):
    """Lock keys in a stable order; counters survive expected failed responses."""
    now=timezone.now()
    buckets=[]
    for value,limit,cooldown in sorted(keys):
        key=fingerprint(value)
        RateBucket.objects.get_or_create(key=key,defaults={'window_start':now})
        bucket=RateBucket.objects.select_for_update().get(pk=key)
        if bucket.window_start+timedelta(minutes=15)<=now:
            bucket.window_start=now;bucket.count=0;bucket.last_at=None
        buckets.append((bucket,limit,cooldown))
    waits=[]
    for bucket,limit,cooldown in buckets:
        if bucket.count>=limit:waits.append((bucket.window_start+timedelta(minutes=15)-now).total_seconds())
        if bucket.last_at and bucket.last_at+timedelta(seconds=cooldown)>now:
            waits.append((bucket.last_at+timedelta(seconds=cooldown)-now).total_seconds())
    if waits:return False,max(1,math.ceil(max(waits)))
    for bucket,_,_ in buckets:
        bucket.count+=1;bucket.last_at=now;bucket.save()
    return True,0


def password_rate(identifier,source):
    key=fingerprint(identifier.strip().lower())
    with authentication_scope():
        accepted,retry=rate([(f'password:source:{source}',60,0),(f'password:identifier:{key}',10,0)])
        if not accepted:event('password_throttled',source,key,purpose='password')
        return accepted,retry


def password_event(identifier,source,user=None,success=False):
    with authentication_scope():
        if user is None:
            candidates=list(get_user_model().objects.filter(Q(username__iexact=identifier)|Q(email__iexact=identifier))[:2])
            if len(candidates)==1:user=candidates[0]
        event('password_login' if success else 'password_rejected',source,
            fingerprint(identifier.strip().lower()),user=user,purpose='password')
        if success:
            Challenge.objects.filter(user=user,consumed_at__isnull=True).update(consumed_at=timezone.now())


def revoke_user_proofs(user_ids):
    with authentication_scope():
        # User first is the shared lock order for login, recovery and access
        # changes; never hold a session lock while waiting for a challenge.
        ids=list(get_user_model().objects.select_for_update().filter(pk__in=user_ids).order_by('pk').values_list('pk',flat=True))
        AccountSession.objects.filter(user_id__in=ids).update(revoked=True)
        Challenge.objects.filter(user_id__in=ids,consumed_at__isnull=True).update(consumed_at=timezone.now())


def recipient(identifier,slug):
    User=get_user_model()
    candidates=list(User.objects.annotate(email_key=Lower(Trim('email'))).filter(Q(username__iexact=identifier)|Q(email_key=identifier.lower()))[:2])
    if len(candidates)!=1:return None,None
    user=candidates[0]
    email=user.email.strip()
    # A known username must not allow OTP to an address shared with another account.
    if not user.is_active or not email or User.objects.exclude(pk=user.pk).annotate(email_key=Lower(Trim('email'))).filter(Q(email_key=email.lower())|Q(username__iexact=email)).exists():return None,None
    from django.core.validators import validate_email
    try:validate_email(email)
    except PasswordError:return None,None
    if not user_allowed(user,slug or None):return None,None
    tenant=Manufacturer.objects.filter(slug=slug,active=True).first() if slug else None
    return user,tenant


def deliver(user,tenant,purpose,code):
    brand=' '.join((tenant.name if tenant else 'ZentroTechnologies LLP').split())
    colour=tenant.primary_color if tenant and re.fullmatch(r'#[0-9a-fA-F]{6}',tenant.primary_color) else '#087f74'
    operation='sign in' if purpose=='login' else 'reset your password'
    text=f'{brand}\n\nUse {code} to {operation}. This code expires in five minutes and can be used once.\n\nDo not share this code. If you did not request it, ignore this email and contact your administrator.'
    image=None
    if tenant and tenant.logo:
        try:
            with tenant.logo.open('rb') as uploaded:data=uploaded.read(2*1024*1024+1)
            if len(data)<=2*1024*1024:
                image=MIMEImage(data)
                image.add_header('Content-ID','<manufacturer-brand-logo>')
                image.add_header('Content-Disposition','inline',filename='company-logo.png')
        except (OSError,ValueError,TypeError):
            image=None
    logo='<img src="cid:manufacturer-brand-logo" alt="'+escape(brand)+' logo" style="max-width:180px;max-height:80px">' if image else ''
    html=f'<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;border-top:5px solid {colour};padding:24px">{logo}<h1>{escape(brand)}</h1><p>Use this code to {operation}:</p><p style="font-size:32px;letter-spacing:8px;color:{colour}"><strong>{code}</strong></p><p>This code expires in five minutes and can be used once. Do not share it.</p><p>If you did not request it, ignore this email and contact your administrator.</p></div>'
    message=EmailMultiAlternatives(f'{brand} — email code',text,formataddr((brand,settings.DEFAULT_FROM_EMAIL)),[user.email.strip()])
    message.attach_alternative(html,'text/html')
    if image:
        message.mixed_subtype='related'
        message.attach(image)
    return message.send(fail_silently=False)==1


def request_code(values,browser,source):
    identifier=values['identifier'].strip().lower()
    key=fingerprint(identifier)
    purpose=values['purpose']
    with authentication_scope():
        accepted,retry=rate([(f'request:source:{source}',20,0),(f'request:identifier:{key}',3,60)])
        if not accepted:
            event('request_throttled',source,key,purpose=purpose)
            return {'detail':f'Too many code requests. Try again in {retry} seconds.','retry_after':retry},429
        if not delivery_ready():
            event('delivery_unavailable',source,key,purpose=purpose)
            return {'detail':'Email verification is not configured. Use password sign-in or contact your administrator.'},503
        user,tenant=recipient(identifier,values['manufacturer'])
        if user:
            user=get_user_model().objects.select_for_update().get(pk=user.pk)
            # Re-evaluate after locking against concurrent deactivation or email edits.
            user,tenant=recipient(identifier,values['manufacturer'])
        now=timezone.now()
        if user:
            Challenge.objects.filter(user=user,purpose=purpose,browser_hash=fingerprint(browser),consumed_at__isnull=True).update(consumed_at=now)
        code=generate_code()
        challenge=Challenge.objects.create(user=user,manufacturer=tenant,identifier_hash=key,
            browser_hash=fingerprint(browser),credential_hash=credential_hash(user) if user else '',purpose=purpose,
            code_hash=make_password(code),expires_at=now+timedelta(seconds=300))
        delivered=False
        if user:
            try:delivered=deliver(user,tenant,purpose,code)
            except Exception:
                # Never return transport exceptions: they can contain addresses or credentials.
                delivered=False
            if not delivered:
                event('delivery_failed',source,key,challenge,user,purpose,tenant)
                challenge.consumed_at=now
        challenge.delivered=delivered
        challenge.save(update_fields=['delivered','consumed_at'])
        event('code_requested',source,key,challenge,user,purpose,tenant)
        # Uniform response for unknown, inactive, ambiguous, suspended and eligible accounts.
        return {'challenge':str(challenge.pk),'purpose':purpose,'expires_in':300,'resend_after':60,'detail':GENERIC_REQUEST},200


def verify_code(values,browser,source):
    with authentication_scope():
        accepted,retry=rate([(f'verify:source:{source}',60,0)])
        if not accepted:
            event('verification_throttled',source,purpose=values['purpose'])
            return {'detail':f'Too many verification requests. Try again in {retry} seconds.','retry_after':retry},429
        original=Challenge.objects.filter(pk=values['challenge'],browser_hash=fingerprint(browser),purpose=values['purpose']).first()
        if not original:
            event('code_rejected',source,purpose=values['purpose'])
            return {'detail':GENERIC_INVALID},400
        user=None
        if original.user_id:
            user=get_user_model().objects.select_for_update().get(pk=original.user_id)
        challenge=Challenge.objects.select_for_update().get(pk=original.pk)
        now=timezone.now()
        live=not challenge.consumed_at and challenge.expires_at>now and challenge.attempts<5 and challenge.delivered
        match=check_password(values['code'],challenge.code_hash)
        eligible=False
        if user and user.is_active and constant_time_compare(challenge.credential_hash,credential_hash(user)):
            current,_=recipient(user.username,challenge.manufacturer.slug if challenge.manufacturer_id else '')
            eligible=bool(current and current.pk==user.pk)
        if not (live and match and eligible):
            if not challenge.consumed_at:
                challenge.attempts=min(challenge.attempts+1,5)
                if challenge.attempts>=5:challenge.consumed_at=now
                challenge.save(update_fields=['attempts','consumed_at'])
            event('code_rejected',source,challenge.identifier_hash,challenge,user,values['purpose'],challenge.manufacturer)
            return {'detail':GENERIC_INVALID},400
        if values['purpose']=='recovery':
            try:validate_password(values['new_password'],user=user)
            except PasswordError as error:
                event('password_policy_rejected',source,challenge.identifier_hash,challenge,user,'recovery',challenge.manufacturer)
                return {'new_password':error.messages},400
            if user.check_password(values['new_password']):
                return {'new_password':['Choose a different password from your current password.']},400
            user.set_password(values['new_password']);user.save(update_fields=['password'])
            AccountSession.objects.filter(user=user).update(revoked=True)
            token=None
        else:
            token=issue_token(user)
        Challenge.objects.filter(user=user,consumed_at__isnull=True).update(consumed_at=now)
        event('password_reset' if values['purpose']=='recovery' else 'otp_login',source,challenge.identifier_hash,
            challenge,user,values['purpose'],challenge.manufacturer)
        if token:
            slug=challenge.manufacturer.slug if challenge.manufacturer_id else ''
            return {'token':token,'redirect':'/?manufacturer='+slug if slug else '/', 'expires_in':settings.JWT_ACCESS_SECONDS},200
        return {'detail':'Password reset. Sign in with your new password. All previous sessions and email codes are revoked.'},200
