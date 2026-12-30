"""Human remarks are optional on routine saves; audit metadata is not."""
from rest_framework.exceptions import ValidationError


def audit_remark(value):
    """Preserve supplied remarks; explicitly label system-generated audit text."""
    value=(value or '').strip()
    if not value:
        return 'No manual remarks supplied; action recorded automatically.'
    if len(value)<10:
        return 'Remarks: '+value
    return value


def require_manual_reason(value, action):
    if len((value or '').strip())<10:
        raise ValidationError({'reason': f'Enter a reason of at least 10 characters to {action}.'})
