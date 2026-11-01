from django.urls import path
from . import views
from . import shipping_views as shipping

urlpatterns=[path('<slug:tenant>/planning/',views.PlanningAPI.as_view()),
    path('<slug:tenant>/shipping-planning/',shipping.ShippingPlanningAPI.as_view()),
    path('<slug:tenant>/shipments/',shipping.ShipmentsAPI.as_view()),
    path('<slug:tenant>/shipments/<int:pk>/',shipping.ShipmentAPI.as_view()),
    path('<slug:tenant>/shipments/<int:pk>/actions/',shipping.ShipmentActionAPI.as_view()),
    path('<slug:tenant>/shipments/<int:pk>/transit/',shipping.TransitAPI.as_view()),
    path('<slug:tenant>/shipments/<int:pk>/deliveries/',shipping.DeliveriesAPI.as_view()),
    path('<slug:tenant>/shipments/<int:pk>/returns/',shipping.ReturnsAPI.as_view()),
    path('<slug:tenant>/shipments/<int:pk>/return-sources/',shipping.ReturnSourcesAPI.as_view()),
    path('<slug:tenant>/shipments/<int:pk>/losses/',shipping.LossesAPI.as_view()),
    path('<slug:tenant>/shipments/<int:pk>/history/',shipping.ShipmentHistoryAPI.as_view()),
    path('<slug:tenant>/shipments/<int:pk>/attachments/',shipping.ShipmentAttachmentAPI.as_view()),
    path('<slug:tenant>/shipments/<int:pk>/attachments/<int:attachment>/',shipping.ShipmentAttachmentAPI.as_view()),
    path('<slug:tenant>/packs/',views.PacksAPI.as_view()),
    path('<slug:tenant>/packs/<int:pk>/',views.PackAPI.as_view()),
    path('<slug:tenant>/packs/<int:pk>/actions/',views.ActionAPI.as_view()),
    path('<slug:tenant>/packs/<int:pk>/history/',views.HistoryAPI.as_view()),
    path('<slug:tenant>/packs/<int:pk>/attachments/',views.AttachmentAPI.as_view()),
    path('<slug:tenant>/packs/<int:pk>/attachments/<int:attachment>/',views.AttachmentAPI.as_view())]
