from django.urls import path
from .views import MasterAPI, HistoryAPI

urlpatterns = [
    path('<slug:tenant>/<str:kind>/',MasterAPI.as_view()),
    path('<slug:tenant>/<str:kind>/<int:pk>/',MasterAPI.as_view()),
    path('<slug:tenant>/<str:kind>/<int:pk>/history/',HistoryAPI.as_view()),
]
