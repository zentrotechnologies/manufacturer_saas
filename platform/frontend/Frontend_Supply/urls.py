from django.urls import path
from .views import workspace

urlpatterns=[path('supply/',workspace,name='supply')]
