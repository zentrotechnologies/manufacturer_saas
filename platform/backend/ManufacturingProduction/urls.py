from django.urls import path
from . import views

urlpatterns=[
    path('<slug:tenant>/planning/',views.PlanningAPI.as_view()),
    path('<slug:tenant>/jobs/',views.JobsAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/',views.JobAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/actions/',views.ActionAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/materials/<int:material>/actions/',views.MaterialAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/materials/<int:material>/reservations/',views.ReservationsAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/material-entries/',views.MaterialEntriesAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/operation-entries/',views.OperationEntriesAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/operations/<int:operation>/entries/',views.OperationEntriesAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/operations/<int:operation>/assignment/',views.AssignmentAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/outputs/',views.OutputsAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/outputs/<int:output>/actions/',views.OutputActionAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/history/',views.HistoryAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/attachments/',views.AttachmentAPI.as_view()),
    path('<slug:tenant>/jobs/<int:pk>/attachments/<int:attachment>/',views.AttachmentAPI.as_view()),
]
