from django.urls import path
from .views import workspace
urlpatterns=[path('notifications/',workspace,name='notifications')]
