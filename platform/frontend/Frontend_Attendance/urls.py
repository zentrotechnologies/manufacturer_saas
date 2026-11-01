from django.urls import path
from .views import workplaces,attendance
urlpatterns=[path('workplaces/',workplaces,name='attendance-workplaces'),path('attendance/',attendance,name='employee-attendance')]
