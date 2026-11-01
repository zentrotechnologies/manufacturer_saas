from django.urls import path
from .views import workspace

urlpatterns=[path('production/',workspace,name='production')]
