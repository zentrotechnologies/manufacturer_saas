from django.urls import path
from . import views

urlpatterns=[path('<slug:tenant>/employees/',views.ProfilesAPI.as_view()),
    path('<slug:tenant>/employees/<int:pk>/',views.ProfileAPI.as_view()),
    path('<slug:tenant>/employees/<int:pk>/lifecycle/',views.LifecycleAPI.as_view()),
    path('<slug:tenant>/employees/<int:pk>/managers/',views.ManagersAPI.as_view()),
    path('<slug:tenant>/employees/<int:pk>/reset-password/',views.ResetAPI.as_view()),
    path('<slug:tenant>/employees/<int:pk>/history/',views.HistoryAPI.as_view()),
    path('<slug:tenant>/manager-options/',views.ManagerOptionsAPI.as_view())]

from . import hr_views
urlpatterns += [
 path('<slug:tenant>/workforce/payroll/<int:pk>/entries/',hr_views.EntryAPI.as_view(),{'kind':'payroll'}),
 path('<slug:tenant>/workforce/joining/<int:pk>/documents/',hr_views.JoiningUploadAPI.as_view(),{'kind':'joining'}),
 path('<slug:tenant>/workforce/documents/<int:pk>/download/',hr_views.DocumentDownloadAPI.as_view(),{'kind':'documents'}),
 path('<slug:tenant>/workforce/<str:kind>/',hr_views.WorkforceAPI.as_view()),
 path('<slug:tenant>/workforce/<str:kind>/<int:pk>/',hr_views.WorkforceAPI.as_view()),
 path('<slug:tenant>/workforce/<str:kind>/<int:pk>/history/',hr_views.WorkforceHistoryAPI.as_view()),
]
