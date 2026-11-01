from django.urls import path
from .views import workspace

urlpatterns=[path('access/',workspace,name='subscription-workspace')]
