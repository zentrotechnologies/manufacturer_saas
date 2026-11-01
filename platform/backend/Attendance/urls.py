from django.urls import path
from . import views

urlpatterns=[path('<slug:tenant>/workplaces/',views.WorkplacesAPI.as_view()),
             path('<slug:tenant>/status/',views.AttendanceStatusAPI.as_view()),
             path('<slug:tenant>/punches/',views.PunchesAPI.as_view()),
             path('<slug:tenant>/sessions/',views.AttendanceSessionsAPI.as_view()),
             path('<slug:tenant>/workplaces/<int:pk>/',views.WorkplaceAPI.as_view()),
             path('<slug:tenant>/workplaces/<int:pk>/history/',views.WorkplaceHistoryAPI.as_view())]
