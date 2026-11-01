"""Opt-in single-proxy client address handling for the protected Unix socket."""
from ipaddress import ip_address
from django.conf import settings
from django.http import HttpResponseBadRequest


class TrustedProxyClientIPMiddleware:
    def __init__(self,get_response):self.get_response=get_response

    def __call__(self,request):
        if settings.TRUST_PROXY_CLIENT_IP:
            value=request.META.get('HTTP_X_REAL_IP','')
            try:
                if not isinstance(value,str) or '%' in value or value!=value.strip():raise ValueError
                address=ip_address(value)
            except ValueError:
                return HttpResponseBadRequest('A valid address from the trusted proxy is required.')
            request.META['REMOTE_ADDR']=address.compressed
        return self.get_response(request)
