from django.urls import path
from . import views


urlpatterns=[
    path('<slug:tenant>/policy/',views.PolicyAPI.as_view()),
    path('<slug:tenant>/invoices/',views.InvoicesAPI.as_view()),
    path('<slug:tenant>/invoices/<int:pk>/',views.InvoiceAPI.as_view()),
    path('<slug:tenant>/invoices/<int:pk>/actions/',views.InvoiceActionAPI.as_view()),
    path('<slug:tenant>/invoices/<int:pk>/payments/',views.PaymentsAPI.as_view()),
    path('<slug:tenant>/invoices/<int:pk>/history/',views.HistoryAPI.as_view()),
    path('<slug:tenant>/history/',views.HistoryAPI.as_view()),
]
