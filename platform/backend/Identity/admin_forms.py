from django.contrib.auth.forms import UserChangeForm,UserCreationForm
from django.core.exceptions import ValidationError
from .context import authentication_scope
from .models import Identifier


class CanonicalIdentityMixin:
    def clean(self):
        data=super().clean()
        keys={str(data.get(k,'')).strip().lower() for k in ['username','email']}-{''}
        with authentication_scope():
            if Identifier.objects.filter(key__in=keys).exclude(user_id=self.instance.pk).exists():
                raise ValidationError('This username or email is already assigned to another account identity.')
        return data


class CanonicalUserChangeForm(CanonicalIdentityMixin,UserChangeForm):
    pass


class CanonicalUserCreationForm(CanonicalIdentityMixin,UserCreationForm):
    pass
