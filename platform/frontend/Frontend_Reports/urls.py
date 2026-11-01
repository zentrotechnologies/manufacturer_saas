from django.urls import path
from .views import workspace
urlpatterns=[path('reports/',workspace,name='manufacturing-reports')]
