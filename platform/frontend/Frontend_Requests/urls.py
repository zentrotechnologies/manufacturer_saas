from django.urls import path
from .views import workspace
urlpatterns=[path('requests/',workspace,name='employee-requests')]
