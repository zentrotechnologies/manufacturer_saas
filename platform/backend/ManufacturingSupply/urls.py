from django.urls import path
from . import views

urlpatterns=[
    path('<slug:tenant>/documents/',views.DocumentsAPI.as_view()),
    path('<slug:tenant>/documents/<int:pk>/',views.DocumentAPI.as_view()),
    path('<slug:tenant>/documents/<int:pk>/actions/',views.ActionAPI.as_view()),
    path('<slug:tenant>/documents/<int:pk>/history/',views.HistoryAPI.as_view()),
    path('<slug:tenant>/documents/<int:pk>/attachments/',views.AttachmentAPI.as_view()),
    path('<slug:tenant>/documents/<int:pk>/attachments/<int:attachment>/',views.AttachmentAPI.as_view()),
    path('<slug:tenant>/locations/',views.LocationsAPI.as_view()),
    path('<slug:tenant>/locations/<int:location>/',views.LocationAPI.as_view()),
    path('<slug:tenant>/balances/',views.BalancesAPI.as_view()),
    path('<slug:tenant>/movements/',views.MovementsAPI.as_view()),
]
