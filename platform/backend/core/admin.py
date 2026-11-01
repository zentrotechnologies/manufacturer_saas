from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin
from Identity.admin_forms import CanonicalUserChangeForm,CanonicalUserCreationForm
from .models import Manufacturer, Membership, Workflow

# Platform configuration only. Business orders/events are deliberately absent.
admin.site.site_header = 'ZentroTechnologies LLP — Platform Administration'
admin.site.register([Manufacturer, Workflow])


@admin.register(Membership)
class MembershipAuditAdmin(admin.ModelAdmin):
    list_display=['manufacturer','user','role','active']
    def has_add_permission(self,request):return False
    def has_change_permission(self,request,obj=None):return False
    def has_delete_permission(self,request,obj=None):return False


class PlatformAdminAuthenticationForm(AdminAuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_superuser:
            raise ValidationError('Platform administrator access required.',code='invalid_login')


# Manufacturer staff flags must never become a maintenance-admin bypass.
admin.site.login_form = PlatformAdminAuthenticationForm
admin.site.has_permission = lambda request: bool(request.user.is_active and request.user.is_staff and request.user.is_superuser)


admin.site.unregister(get_user_model())


@admin.register(get_user_model())
class CanonicalUserAdmin(UserAdmin):
    form=CanonicalUserChangeForm
    add_form=CanonicalUserCreationForm
