import uuid
from unittest import skipUnless
from django.contrib.auth import get_user_model
from django.db import connection,transaction,IntegrityError,DatabaseError
from django.test import TestCase,TransactionTestCase,Client
from rest_framework.test import APIClient
from core.models import Membership,AccountSession
from core.testing import licensed_manufacturer
from core.jwt import issue_token
from core.tenancy import tenant_scope,set_context
from Identity.models import Contact,Identifier
from .models import Profile,ReportingLine,Event


class PeopleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.tenant=licensed_manufacturer(name='People factory',slug='people-test',industry='Manufacturing')
        cls.other=licensed_manufacturer(name='Other people factory',slug='people-other',industry='Manufacturing')
        cls.admin=User.objects.create_user(username='people-admin',email='people-admin@example.com',password='Admin-Confirmed-741!')
        cls.worker=User.objects.create_user(username='people-worker',email='worker@example.com',password='Worker-Confirmed-741!')
        cls.manager=User.objects.create_user(username='people-manager',email='manager@example.com',password='Manager-Confirmed-741!')
        cls.platform=User.objects.create_superuser(username='people-platform',email='platform-people@example.com',password='Platform-Confirmed-741!')
        cls.admin_member=Membership.objects.create(manufacturer=cls.tenant,user=cls.admin,role='admin')
        cls.worker_member=Membership.objects.create(manufacturer=cls.tenant,user=cls.worker,role='employee')
        cls.manager_member=Membership.objects.create(manufacturer=cls.tenant,user=cls.manager,role='employee')
        cls.worker_profile=Profile.objects.get(membership=cls.worker_member)
        cls.manager_profile=Profile.objects.get(membership=cls.manager_member)

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.root='/api/People/people-test/'

    def payload(self,**changes):
        return {'employee_code':'EMP-001','department':'Production','designation':'Assembly technician',
            'employment_type':'permanent','joined_on':'2026-10-01','work_location':'Factory floor',
            'notes':'Work profile fixture only.','first_name':'New Worker','email':'new-worker@example.com',
            'mobile':'+919876543210','reason':'Onboarded after verifying the actual work assignment.',**changes}

    def create(self,**changes):
        response=self.api.post(self.root+'employees/',{'username':'new-worker','password':'Employee-Confirmed-741!',**self.payload(**changes)},format='json')
        self.assertEqual(response.status_code,201,response.data)
        return response.data

    def edit(self,obj,**changes):
        body={k:obj[k] for k in ['employee_code','department','designation','employment_type','joined_on','work_location','notes','first_name','email','mobile']}
        body.update(version=obj['version'],reason='Verified work profile details with administrator.',**changes)
        return self.api.patch(self.root+f'employees/{obj["id"]}/',body,format='json')

    def profile(self,pk):
        response=self.api.get(self.root+f'employees/{pk}/')
        self.assertEqual(response.status_code,200,response.data)
        return response.data

    def managers(self,pk,version,ids):
        return self.api.post(self.root+f'employees/{pk}/managers/',{'version':version,'managers':ids,'reason':'Verified the assigned reporting responsibilities.'},format='json')

    def lifecycle(self,obj,action,password='Admin-Confirmed-741!'):
        return self.api.post(self.root+f'employees/{obj["id"]}/lifecycle/',{'version':obj['version'],'action':action,
            'operator_password':password,'reason':'Verified employee lifecycle change with manufacturer admin.'},format='json')

    def test_creation_is_atomic_detailed_and_never_returns_password(self):
        obj=self.create()
        user=get_user_model().objects.get(username='new-worker')
        self.assertTrue(user.check_password('Employee-Confirmed-741!'))
        self.assertFalse(user.is_staff)
        self.assertEqual(Contact.objects.get(user=user).mobile,'+919876543210')
        self.assertEqual(obj['role'],'employee')
        self.assertFalse(obj['setup_required'])
        self.assertNotIn('Employee-Confirmed-741!',str(obj))
        self.assertEqual(Event.objects.get().action,'created')

    def test_duplicate_code_phone_and_namespace_roll_back_new_user(self):
        self.create()
        for changes in [{'employee_code':'EMP-001','mobile':''},
                        {'employee_code':'EMP-002','mobile':'+919876543210'},
                        {'employee_code':'EMP-003','mobile':'','username':'+919876543210'}]:
            response=self.api.post(self.root+'employees/',{'username':'duplicate-worker','password':'Employee-Confirmed-741!',
                **self.payload(email='unique-worker@example.com'),**changes},format='json')
            self.assertEqual(response.status_code,409,response.data)
        self.assertFalse(get_user_model().objects.filter(username='duplicate-worker').exists())
        self.assertEqual(Profile.objects.filter(employee_code__startswith='EMP-').count(),1)

    def test_weak_password_invalid_phone_unknown_fields_create_nothing(self):
        for changes in [{'password':'123'},{'mobile':'9876543210'},{'is_superuser':True},{'role':'admin'}]:
            response=self.api.post(self.root+'employees/',{'username':'bad-worker','password':'Employee-Confirmed-741!',**self.payload(),**changes},format='json')
            self.assertEqual(response.status_code,400,response.data)
        self.assertFalse(get_user_model().objects.filter(username='bad-worker').exists())

    def test_profile_edit_version_and_contact_reauthentication(self):
        obj=self.create()
        changed=self.edit(obj,designation='Senior assembly technician')
        self.assertEqual(changed.status_code,200,changed.data)
        self.assertEqual(self.edit(obj).status_code,409)
        changed=self.edit(changed.data,mobile='+919876543211')
        self.assertEqual(changed.status_code,400)
        current=self.profile(obj['id'])
        changed=self.edit(current,mobile='+919876543211',operator_password='Admin-Confirmed-741!')
        self.assertEqual(changed.status_code,200,changed.data)
        self.assertEqual(changed.data['mobile'],'+919876543211')

    def test_deactivation_reactivation_revokes_old_jwt_and_keeps_history(self):
        obj=self.create();user=get_user_model().objects.get(username='new-worker')
        old=issue_token(user)
        self.assertEqual(self.lifecycle(obj,'deactivate','Wrong').status_code,400)
        response=self.lifecycle(obj,'deactivate')
        self.assertEqual(response.status_code,200,response.data)
        self.assertFalse(response.data['membership_active'])
        self.assertTrue(AccountSession.objects.get(user=user).revoked)
        response=self.lifecycle(response.data,'reactivate')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(APIClient().get('/api/workspace/context/',HTTP_AUTHORIZATION='Bearer '+old).status_code,401)
        self.assertEqual(Event.objects.filter(employee_id=obj['id']).count(),3)

    def test_platform_has_no_employee_business_or_reactivation_bypass(self):
        obj=self.create();obj=self.lifecycle(obj,'deactivate').data
        self.api.force_authenticate(self.platform)
        self.assertEqual(self.api.get(self.root+'employees/').status_code,404)
        self.assertEqual(self.lifecycle(obj,'reactivate','Platform-Confirmed-741!').status_code,404)
        self.assertEqual(self.api.post(self.root+'employees/',{},format='json').status_code,404)

    def test_employee_own_read_other_employee_and_write_denied(self):
        self.api.force_authenticate(self.worker)
        result=self.api.get(self.root+'employees/').data
        self.assertEqual(result['count'],1)
        self.assertFalse(result['can_manage'])
        self.assertEqual(self.api.get(self.root+f'employees/{self.manager_profile.pk}/').status_code,404)
        self.assertEqual(self.api.patch(self.root+f'employees/{self.worker_profile.pk}/',{},format='json').status_code,403)
        self.assertEqual(self.api.get('/api/People/people-other/employees/').status_code,404)

    def test_reporting_managers_are_tenant_active_nonself_and_acyclic(self):
        obj=self.profile(self.worker_profile.pk)
        self.assertEqual(self.managers(obj['id'],obj['version'],[self.worker_member.pk]).status_code,400)
        other_member=Membership.objects.create(manufacturer=self.other,user=self.platform,role='admin')
        self.assertEqual(self.managers(obj['id'],obj['version'],[other_member.pk]).status_code,400)
        result=self.managers(obj['id'],obj['version'],[self.manager_member.pk,self.admin_member.pk])
        self.assertEqual(result.status_code,200,result.data)
        manager=self.profile(self.manager_profile.pk)
        self.assertEqual(self.managers(manager['id'],manager['version'],[self.worker_member.pk]).status_code,400)
        self.assertEqual(ReportingLine.objects.filter(active=True).count(),2)

    def test_managers_see_work_profiles_not_private_notes_contact_history(self):
        obj=self.create()
        self.assertEqual(self.managers(obj['id'],0,[self.manager_member.pk]).status_code,200)
        self.api.force_authenticate(self.manager)
        result=self.profile(obj['id'])
        self.assertEqual(result['mobile'],'')
        self.assertEqual(result['notes'],'')
        self.assertEqual(self.api.get(self.root+f'employees/{obj["id"]}/history/').status_code,403)

    def test_manager_deactivation_ends_assignments_without_silent_restore(self):
        obj=self.profile(self.worker_profile.pk)
        self.assertEqual(self.managers(obj['id'],0,[self.manager_member.pk]).status_code,200)
        manager=self.profile(self.manager_profile.pk)
        result=self.lifecycle(manager,'deactivate')
        self.assertEqual(result.status_code,200,result.data)
        self.assertEqual(ReportingLine.objects.filter(active=True).count(),0)
        self.assertEqual(self.lifecycle(result.data,'reactivate').status_code,200)
        self.assertEqual(ReportingLine.objects.filter(active=True).count(),0)
        self.assertEqual(Profile.objects.get(pk=obj['id']).version,2)

    def test_administrator_password_reset_strength_protection_and_audit(self):
        obj=self.create();user=get_user_model().objects.get(username='new-worker');old=issue_token(user)
        root=self.root+f'employees/{obj["id"]}/reset-password/'
        data={'version':obj['version'],'new_password':'123','confirm_password':'123','operator_password':'Admin-Confirmed-741!',
            'reason':'Verified the employee reset request before replacing password.'}
        self.assertEqual(self.api.post(root,data,format='json').status_code,400)
        data.update(new_password='Changed-Employee-Only-982!',confirm_password='Changed-Employee-Only-982!')
        response=self.api.post(root,data,format='json')
        self.assertEqual(response.status_code,200,response.data)
        user.refresh_from_db();self.assertTrue(user.check_password('Changed-Employee-Only-982!'))
        self.assertEqual(APIClient().get('/api/workspace/context/',HTTP_AUTHORIZATION='Bearer '+old).status_code,401)
        self.assertEqual(Event.objects.filter(action='administrator_password_reset').count(),1)

    def test_shared_identity_changes_and_protected_administrator_lifecycle_denied(self):
        obj=self.create();user=get_user_model().objects.get(username='new-worker')
        Membership.objects.create(manufacturer=self.other,user=user,role='employee')
        obj=self.profile(obj['id']);self.assertFalse(obj['identity_editable'])
        self.assertEqual(self.edit(obj,email='replacement@example.com',operator_password='Admin-Confirmed-741!').status_code,403)
        admin=self.profile(Profile.objects.get(membership=self.admin_member).pk)
        self.assertEqual(self.lifecycle(admin,'deactivate').status_code,403)

    def test_register_history_and_manager_options_are_paginated(self):
        for number in range(12):
            user=get_user_model().objects.create_user(username=f'pagination-worker-{number}')
            Membership.objects.create(user=user,manufacturer=self.tenant,role='employee')
        result=self.api.get(self.root+'employees/?page=2').data
        self.assertEqual((result['count'],len(result['results'])),(15,5))
        self.assertEqual(self.api.get(self.root+'employees/?search=pagination-worker').data['count'],12)
        self.assertEqual(self.api.get(self.root+'manager-options/?page=2').data['count'],15)
        self.assertEqual(self.api.get(self.root+'employees/?page_size=10000').status_code,400)

    def test_current_manager_selection_includes_all_pages_and_retains_snapshots(self):
        ids=[]
        for number in range(15):
            user=get_user_model().objects.create_user(username=f'manager-page-{number}')
            ids.append(Membership.objects.create(manufacturer=self.tenant,user=user,role='employee').pk)
        result=self.managers(self.worker_profile.pk,0,ids)
        self.assertEqual(result.status_code,200,result.data)
        base=self.root+f'employees/{self.worker_profile.pk}/'
        current=self.api.get(base+'managers/?active=1&page_size=25').data
        self.assertEqual(current['count'],15)
        self.assertEqual(len(current['results']),15)
        self.assertEqual(len(self.api.get(base+'managers/?page=2').data['results']),5)
        history=self.api.get(base+'history/').data['results'][0]
        self.assertEqual(len(history['snapshot']['after']['managers']),15)

    def test_maintenance_membership_editor_cannot_reactivate_and_identity_form_validates_collisions(self):
        self.worker_member.active=False;self.worker_member.save(update_fields=['active'])
        browser=Client();browser.force_login(self.platform)
        result=browser.post(f'/admin/core/membership/{self.worker_member.pk}/change/',{'active':'on'})
        self.assertEqual(result.status_code,403)
        self.worker_member.refresh_from_db();self.assertFalse(self.worker_member.active)
        from Identity.admin_forms import CanonicalUserChangeForm
        form=CanonicalUserChangeForm(instance=self.worker,data={'username':self.worker.username,'email':self.manager.email,
            'first_name':'Worker','last_name':'','is_active':True,'date_joined':self.worker.date_joined})
        self.assertFalse(form.is_valid())
        self.assertIn('already assigned',str(form.non_field_errors()))

    def test_platform_can_assign_unassigned_existing_user_without_changing_credentials(self):
        user=get_user_model().objects.create_user(username='existing-assignment',email='existing-assignment@example.com',password='Existing-Password-741!')
        original=user.password
        self.api.force_authenticate(self.platform)
        options=self.api.get('/api/workspace/unassigned-accounts/').data
        self.assertEqual(options['count'],1)
        result=self.api.post('/api/workspace/people-test/accounts/assign-existing/',{'user':user.pk,'role':'admin',
            'operator_password':'Platform-Confirmed-741!','reason':'Verified the existing account manufacturer assignment.'},format='json')
        self.assertEqual(result.status_code,201,result.data)
        user.refresh_from_db();self.assertEqual(user.password,original)
        self.assertEqual(Membership.objects.get(user=user).manufacturer,self.tenant)
        self.assertTrue(Profile.objects.filter(membership__user=user,employee_code='').exists())
        self.assertEqual(self.api.get('/api/workspace/unassigned-accounts/').data['count'],0)

    def test_existing_assignment_rejects_reactivation_and_manufacturer_admin_bypass(self):
        member=self.worker_member;member.active=False;member.save(update_fields=['active'])
        body={'user':self.worker.pk,'role':'employee','operator_password':'Admin-Confirmed-741!',
            'reason':'This route must not bypass employee lifecycle approval.'}
        self.assertEqual(self.api.post('/api/workspace/people-test/accounts/assign-existing/',body,format='json').status_code,403)
        self.api.force_authenticate(self.platform);body['operator_password']='Platform-Confirmed-741!'
        self.assertEqual(self.api.post('/api/workspace/people-test/accounts/assign-existing/',body,format='json').status_code,400)
        member.refresh_from_db();self.assertFalse(member.active)

    def test_canonical_identity_prevents_case_cross_field_and_mobile_collisions(self):
        User=get_user_model()
        for username,email in [(' PEOPLE-WORKER ','unrelated@example.com'),('new-identity',' WORKER@EXAMPLE.COM '),('worker@example.com','elsewhere@example.com')]:
            with self.assertRaises(IntegrityError),transaction.atomic():User.objects.create_user(username=username,email=email)
        Contact.objects.create(user=self.worker,mobile='+919876543210')
        with self.assertRaises(IntegrityError),transaction.atomic():User.objects.create_user(username='+919876543210')
        self.assertEqual(Identifier.objects.get(key='worker@example.com').user_id,self.worker.pk)

    @skipUnless(connection.vendor=='postgresql','PostgreSQL RLS required')
    def test_runtime_rls_snapshot_privacy_composites_and_reactivation_guard(self):
        obj=self.create()
        self.managers(obj['id'],0,[self.manager_member.pk])
        role='people_test_'+uuid.uuid4().hex[:16]
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS')
            cursor.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
            cursor.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO {role}')
            cursor.execute(f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}')
            cursor.execute(f'SET LOCAL ROLE {role}')
        try:
            set_context();self.assertEqual(Profile.objects.count(),0)
            with tenant_scope(self.manager.pk,self.tenant.pk):
                self.assertEqual(Profile.objects.count(),2)
                self.assertEqual(Event.objects.count(),0)
                self.assertEqual(Identifier.objects.count(),0)
                self.assertEqual(Profile.objects.filter(pk=obj['id']).update(notes='Forbidden'),0)
            with tenant_scope(self.admin.pk,self.tenant.pk):
                self.assertEqual(Event.objects.filter(employee_id=obj['id']).update(reason='Forbidden'),0)
                with self.assertRaises(DatabaseError),transaction.atomic():
                    Profile.objects.filter(pk=obj['id']).update(manufacturer=self.other)
                Membership.objects.filter(pk=obj['membership_id']).update(active=False)
            set_context(self.platform.pk)
            with self.assertRaises(DatabaseError),transaction.atomic():
                Membership.objects.filter(pk=obj['membership_id']).update(active=True)
            with tenant_scope(self.admin.pk,self.tenant.pk):
                Membership.objects.filter(pk=obj['membership_id']).update(active=True)
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')


@skipUnless(connection.vendor=='postgresql','PostgreSQL namespace concurrency required')
class ConcurrentIdentityTests(TransactionTestCase):
    def test_simultaneous_cross_field_identity_claim_has_one_owner(self):
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections,close_old_connections
        def create(username,email):
            close_old_connections()
            try:
                try:
                    with transaction.atomic():get_user_model().objects.create_user(username=username,email=email)
                    return 'created'
                except IntegrityError:return 'conflict'
            finally:connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(create,'cross-field-identity','first@example.com'),pool.submit(create,'other-cross-identity','CROSS-FIELD-IDENTITY')]
            self.assertEqual(sorted(j.result(timeout=20) for j in jobs),['conflict','created'])
        self.assertEqual(get_user_model().objects.count(),1)
        self.assertEqual(Identifier.objects.filter(key='cross-field-identity').count(),1)
