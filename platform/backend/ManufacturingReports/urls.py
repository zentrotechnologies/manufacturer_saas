from django.urls import path
from .views import ReportAPI,ExportAPI,ExportHistoryAPI
from .overview import OverviewAPI
urlpatterns=[path('<slug:tenant>/overview/',OverviewAPI.as_view()),path('<slug:tenant>/exports/',ExportHistoryAPI.as_view()),path('<slug:tenant>/<str:report>/',ReportAPI.as_view()),path('<slug:tenant>/<str:report>/export/',ExportAPI.as_view())]
