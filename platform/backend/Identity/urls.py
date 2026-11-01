from django.urls import path
from .views import CapabilitiesAPI,ChallengeAPI,VerifyAPI,SecurityHistoryAPI

urlpatterns=[path('capabilities/',CapabilitiesAPI.as_view()),path('challenges/',ChallengeAPI.as_view()),
    path('verify/',VerifyAPI.as_view()),path('events/',SecurityHistoryAPI.as_view())]
