from django.urls import path
from .views import workspace,workforce
urlpatterns=[path('workforce/',workforce,name='workforce'),path('people/',workspace,name='employee-workspace')]
