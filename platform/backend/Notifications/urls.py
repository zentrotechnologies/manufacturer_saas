from django.urls import path
from . import views
urlpatterns=[
    path('<slug:tenant>/inbox/',views.InboxAPI.as_view()),
    path('<slug:tenant>/inbox/<int:pk>/read/',views.ReadAPI.as_view()),
    path('<slug:tenant>/preferences/',views.PreferenceAPI.as_view()),
    path('<slug:tenant>/preferences/history/',views.PreferenceHistoryAPI.as_view()),
    path('<slug:tenant>/deliveries/',views.QueueAPI.as_view()),
    path('<slug:tenant>/deliveries/<int:pk>/retry/',views.RetryAPI.as_view()),
    path('<slug:tenant>/deliveries/<int:pk>/history/',views.DeliveryHistoryAPI.as_view()),
]
