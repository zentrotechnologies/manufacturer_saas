from django.urls import path
from .views import workspace,shipments

urlpatterns=[path('fulfilment/',workspace,name='fulfilment-workspace'),path('shipments/',shipments,name='shipment-workspace')]
