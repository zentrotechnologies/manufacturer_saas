from django.urls import path
from .views import DocumentsAPI,DocumentAPI,DocumentActionAPI,AttachmentAPI,QuotationPDFAPI
from .master_defaults import MasterDefaultsAPI
from .master_lookup import CommercialMasterLookupAPI

app_name='Commercial'
urlpatterns=[
    path('<slug:tenant>/master-lookup/<str:kind>/',CommercialMasterLookupAPI.as_view(),name='master-lookup'),
    path('<slug:tenant>/master-defaults/<str:kind>/<int:pk>/',MasterDefaultsAPI.as_view(),name='master-defaults'),
    path('<slug:tenant>/documents/',DocumentsAPI.as_view(),name='documents'),
    path('<slug:tenant>/documents/<int:pk>/offer.pdf',QuotationPDFAPI.as_view(),name='quotation-pdf'),
    path('<slug:tenant>/documents/<int:pk>/',DocumentAPI.as_view(),name='document'),
    path('<slug:tenant>/documents/<int:pk>/actions/',DocumentActionAPI.as_view(),name='action'),
    path('<slug:tenant>/documents/<int:pk>/attachments/',AttachmentAPI.as_view(),name='upload'),
    path('<slug:tenant>/documents/<int:pk>/attachments/<int:attachment>/',AttachmentAPI.as_view(),name='attachment'),
]

from .email_views import QuotationEmailAPI
urlpatterns += [path('<slug:tenant>/documents/<int:pk>/emails/',QuotationEmailAPI.as_view(),name='quotation-email')]

from ManufacturingFulfilment.execution_views import ExecutionAPI, AcceptancesAPI, AcceptanceEvidenceAPI
urlpatterns += [
    path('<slug:tenant>/documents/<int:pk>/execution/', ExecutionAPI.as_view()),
    path('<slug:tenant>/documents/<int:pk>/service-acceptances/', AcceptancesAPI.as_view()),
    path('<slug:tenant>/documents/<int:pk>/service-acceptances/<int:acceptance>/evidence/', AcceptanceEvidenceAPI.as_view()),
]
