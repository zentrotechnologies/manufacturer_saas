from django.urls import path
from .views import workspace

urlpatterns=[path('engineering/',workspace,name='engineering')]
