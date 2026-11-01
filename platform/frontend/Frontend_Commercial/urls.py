from django.urls import path
from .views import workspace

app_name='Frontend_Commercial'
urlpatterns=[path('commercial/',workspace,name='workspace')]
