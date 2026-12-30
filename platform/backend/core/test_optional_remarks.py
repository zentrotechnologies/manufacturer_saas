from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from rest_framework.exceptions import ValidationError
from rest_framework.fields import empty
from rest_framework.test import APIClient

from core.audit_remarks import audit_remark, require_manual_reason
from core.models import Membership
from core.permission_models import PermissionChange
from core.testing import licensed_manufacturer


class OptionalRemarksFieldsTests(SimpleTestCase):
    def test_routine_fields_allow_omitted_blank_and_short_remarks(self):
        from People.serializers import ProfileInput, ManagersInput
        from People.hr_serializers import JoiningInput, EntryInput
        from core.custom_roles import MatrixInput, AssignmentInput
        from core.permission_views import PolicyInput
        from EmployeeRequests.serializers import TypeInput, RequestInput
        from Attendance.serializers import WorkplaceInput
        from Accounting.serializers import BookInput, YearInput, AccountInput
        from Accounting.journal_serializers import JournalInput
        from Accounting.evidence import EvidenceInput
        from Accounting.review_views import PolicyInput as ReviewPolicyInput
        from Notifications.views import PreferenceInput
        from PlatformAccess.serializers import InvoiceEditInput
        for cls in (ProfileInput, ManagersInput, JoiningInput, EntryInput, MatrixInput,
                    AssignmentInput, PolicyInput, TypeInput, RequestInput, WorkplaceInput,
                    BookInput, YearInput, AccountInput, JournalInput, EvidenceInput,
                    ReviewPolicyInput, PreferenceInput, InvoiceEditInput):
            with self.subTest(serializer=cls.__name__):
                field=cls().fields['reason']
                self.assertEqual(field.run_validation(empty),'')
                self.assertEqual(field.run_validation(''),'')
                self.assertEqual(field.run_validation('OK'),'OK')
                with self.assertRaises(ValidationError):
                    field.run_validation('x'*(field.max_length+1))

    def test_sensitive_input_requires_reason(self):
        from EmployeeRequests.serializers import ActionInput
        from People.hr_serializers import CorrectionInput, ActionInput as HRAction
        from Accounting.evidence import WithdrawalInput
        from Accounting.posting_views import PostInput, ReverseInput
        from PlatformAccess.serializers import InvoiceActionInput, PaymentInput
        from Notifications.views import RetryInput
        for cls in (ActionInput, CorrectionInput, HRAction, WithdrawalInput,
                    PostInput, ReverseInput, InvoiceActionInput, PaymentInput, RetryInput):
            with self.subTest(serializer=cls.__name__):
                field=cls().fields['reason']
                for value in (empty,'','short'):
                    with self.assertRaises(ValidationError):field.run_validation(value)

    def test_automatic_audit_reason_preserves_remarks(self):
        self.assertEqual(audit_remark(''), 'No manual remarks supplied; action recorded automatically.')
        self.assertEqual(audit_remark('  OK  '), 'Remarks: OK')
        self.assertEqual(audit_remark('Approved by admin'), 'Approved by admin')
        with self.assertRaises(ValidationError):require_manual_reason('','deactivate')
        with self.assertRaises(ValidationError):require_manual_reason('short','deactivate')


class OptionalRoleRemarksTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company=licensed_manufacturer(name='Optional remarks fixture',slug='remarks-fixture',industry='Assembly')
        User=get_user_model()
        cls.admin=User.objects.create_user(username='remarks-admin')
        cls.employee=User.objects.create_user(username='remarks-employee')
        Membership.objects.create(manufacturer=cls.company,user=cls.admin,role='admin')
        cls.member=Membership.objects.create(manufacturer=cls.company,user=cls.employee,role='employee')

    def test_role_create_assign_and_deactivation_audit(self):
        api=APIClient();api.force_authenticate(self.admin)
        base='/api/workspace/remarks-fixture/'
        rules=api.get(base+'roles/?template=1').json()['data']['rules']
        created=api.post(base+'roles/',{'version':0,'name':'Routine role','active':True,'rules':rules},format='json')
        self.assertEqual(created.status_code,201,created.data)
        role=created.json()['data']
        self.assertEqual(PermissionChange.objects.get(kind='role',target=role['id']).reason,audit_remark(''))
        result=api.post(base+f'role-members/{self.member.pk}/',{'previous_role_id':None,'role_id':role['id']},format='json')
        self.assertEqual(result.status_code,200,result.data)
        self.member.refresh_from_db()
        self.assertEqual(self.member.assigned_role_id,role['id'])
        event=PermissionChange.objects.get(kind='assignment',target=self.member.pk)
        self.assertEqual(event.actor_id,self.admin.pk)
        self.assertGreaterEqual(len(event.reason),10)
        payload={k:role[k] for k in ('name','rules','version','active')}
        payload['active']=False
        result=api.post(base+f"roles/{role['id']}/",payload,format='json')
        self.assertEqual(result.status_code,400,result.data)
