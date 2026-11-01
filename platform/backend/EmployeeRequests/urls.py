from django.urls import path
from . import views
urlpatterns=[
    path('<slug:tenant>/types/',views.TypesAPI.as_view()),
    path('<slug:tenant>/types/<int:pk>/',views.TypeAPI.as_view()),
    path('<slug:tenant>/types/<int:pk>/history/',views.TypeHistoryAPI.as_view()),
    path('<slug:tenant>/requests/',views.RequestsAPI.as_view()),
    path('<slug:tenant>/requests/<int:pk>/',views.RequestAPI.as_view()),
    path('<slug:tenant>/requests/<int:pk>/actions/',views.ActionAPI.as_view()),
    path('<slug:tenant>/requests/<int:pk>/history/',views.HistoryAPI.as_view()),
    path('<slug:tenant>/requests/<int:pk>/approvers/',views.ApproversAPI.as_view()),
]
