from django.urls import path
from . import views
from . import business_views
from . import branding
from .navigation import navigation
from .permission_views import RolePermissionsAPI, RolePermissionHistoryAPI
from .account_assignment import UnassignedAccountsAPI,AssignAccountAPI

from .custom_roles import EntitlementAPI, RolesAPI, RoleMembersAPI, PermissionChangesAPI

app_name = 'core'
urlpatterns = [
    path('workspace/<slug:tenant>/entitlements/', EntitlementAPI.as_view()),
    path('workspace/<slug:tenant>/roles/', RolesAPI.as_view()),
    path('workspace/<slug:tenant>/roles/<int:pk>/', RolesAPI.as_view()),
    path('workspace/<slug:tenant>/role-members/', RoleMembersAPI.as_view()),
    path('workspace/<slug:tenant>/role-members/<int:pk>/', RoleMembersAPI.as_view()),
    path('workspace/<slug:tenant>/permission-changes/', PermissionChangesAPI.as_view()),
    path('workspace/<slug:tenant>/profile/', branding.profile),
    path('workspace/<slug:tenant>/logo/', branding.upload_logo),
    path('User/login', views.sign_in, name='login'),
    path('User/logout', views.sign_out, name='logout'),
    # Retain the first increment's endpoints while callers adopt User routes.
    path('session/login/', views.sign_in),
    path('session/logout/', views.sign_out),
    path('workspace/context/', views.context),
    path('workspace/navigation/', navigation),
    path('workspace/<slug:tenant>/role-permissions/<str:role>/', RolePermissionsAPI.as_view()),
    path('workspace/<slug:tenant>/role-permissions/<str:role>/history/', RolePermissionHistoryAPI.as_view()),
    path('workspace/summary/', views.summary),
    path('workspace/manufacturers/', views.manufacturers),
    path('workspace/manufacturers/<int:pk>/', views.manufacturer_update),
    path('workspace/<slug:tenant>/accounts/', views.accounts),
    path('workspace/unassigned-accounts/',UnassignedAccountsAPI.as_view()),
    path('workspace/<slug:tenant>/accounts/assign-existing/',AssignAccountAPI.as_view()),
    path('workspace/<slug:tenant>/workflows/', views.workflows),
    path('workspace/<slug:tenant>/orders/', views.orders),
    path('manufacturers/', business_views.manufacturers),
    path('<slug:tenant>/orders/', business_views.orders),
    path('<slug:tenant>/orders/<int:pk>/advance/', business_views.advance),
]
