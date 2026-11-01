import secrets
from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from core.common import page
from core.tenancy import set_context
from .models import Event
from .serializers import ChallengeInput,VerifyInput
from . import services


@method_decorator(csrf_protect,name='dispatch')
class PublicIdentityAPI(GenericAPIView):
    authentication_classes=[]
    permission_classes=[AllowAny]

    def input(self,cls):
        data=cls(data=self.request.data)
        data.is_valid(raise_exception=True)
        return dict(data.validated_data)

    def durable_response(self,data,status):
        # Only these isolated authentication operations may commit expected
        # failure counters/audit. Ordinary failed business requests still roll back.
        self.request._request._persist_auth_failure=True
        response=Response(data,status=status)
        if status==429 and data.get('retry_after'):response['Retry-After']=str(data['retry_after'])
        return response


class CapabilitiesAPI(PublicIdentityAPI):
    def get(self,request):
        available=services.delivery_ready()
        mode=('email' if settings.EMAIL_BACKEND=='django.core.mail.backends.smtp.EmailBackend' else 'local_test') if available else 'unavailable'
        return Response({'email_code_available':available,'delivery_mode':mode,'expires_in':300,'resend_after':60,'max_attempts':5})


class ChallengeAPI(PublicIdentityAPI):
    serializer_class=ChallengeInput
    def post(self,request):
        values=self.input(ChallengeInput)
        browser=request.COOKIES.get(settings.IDENTITY_COOKIE_NAME)
        if not browser or not 32<=len(browser)<=128:browser=secrets.token_urlsafe(32)
        data,status=services.request_code(values,browser,request.META.get('REMOTE_ADDR','unknown'))
        response=self.durable_response(data,status)
        response.set_cookie(settings.IDENTITY_COOKIE_NAME,browser,max_age=1800,httponly=True,
            secure=not settings.DEBUG,samesite='Strict',path='/api/Identity/')
        return response


class VerifyAPI(PublicIdentityAPI):
    serializer_class=VerifyInput
    def post(self,request):
        values=self.input(VerifyInput)
        requested_destination=values.pop('next','')
        data,status=services.verify_code(values,request.COOKIES.get(settings.IDENTITY_COOKIE_NAME,''),
            request.META.get('REMOTE_ADDR','unknown'))
        if status==200 and data.get('token'):
            from core.redirects import login_destination
            data['redirect']=login_destination(requested_destination,data.get('redirect','/'))
        response=self.durable_response(data,status)
        if status==200 and data.get('token'):
            response.set_cookie(settings.JWT_COOKIE_NAME,data['token'],max_age=settings.JWT_ACCESS_SECONDS,
                httponly=True,secure=settings.JWT_COOKIE_SECURE,samesite='Lax')
        elif status==200:
            response.delete_cookie(settings.JWT_COOKIE_NAME,samesite='Lax')
        return response


class SecurityHistoryAPI(GenericAPIView):
    def get(self,request):
        set_context(request.user.pk)
        qs=Event.objects.select_related('user','manufacturer').order_by('-id')
        if not request.user.is_superuser:qs=qs.filter(user=request.user)
        if request.GET.get('purpose') in ['login','recovery','password']:
            qs=qs.filter(purpose=request.GET['purpose'])
        return page(request,qs,lambda e:{'id':e.pk,'action':e.action,'purpose':e.purpose,
            'username':e.user.username if e.user else 'Unresolved account',
            'manufacturer':e.manufacturer.name if e.manufacturer else 'Account access','created_at':e.created_at})
