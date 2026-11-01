from django.urls import path
from . import views

urlpatterns=[
    path('<slug:tenant>/order-lines/',views.OrderLinesAPI.as_view()),
    path('<slug:tenant>/packages/',views.PackagesAPI.as_view()),
    path('<slug:tenant>/packages/<int:pk>/',views.PackageAPI.as_view()),
    path('<slug:tenant>/packages/<int:pk>/actions/',views.ActionAPI.as_view()),
    path('<slug:tenant>/packages/<int:pk>/drawings/',views.DrawingsAPI.as_view()),
    path('<slug:tenant>/packages/<int:pk>/drawings/<int:drawing>/',views.DrawingsAPI.as_view()),
    path('<slug:tenant>/packages/<int:pk>/drawings/<int:drawing>/withdraw/',views.WithdrawDrawingAPI.as_view()),
    path('<slug:tenant>/packages/<int:pk>/history/',views.HistoryAPI.as_view()),
    path('<slug:tenant>/packages/<int:pk>/plan/',views.PlanAPI.as_view()),
]
