from django.urls import path
from .views import workspace

urlpatterns = [path('masters/',workspace,name='masters')]
