from django.urls import path
from . import views

app_name = 'Frontend_Core'
urlpatterns = [
    path('', views.dashboard, name='dashboard'),
    path('permissions/', views.permissions, name='permissions'),
    path('accounts/login/', views.login, name='login'),
    path('m/<slug:tenant>/login/', views.login, name='manufacturer_login'),
]
