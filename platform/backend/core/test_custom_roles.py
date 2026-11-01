from copy import deepcopy
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from core.models import Membership
from core.testing import licensed_manufacturer
from core.permissions import role_rules
from core.permission_models import PermissionChange


class CustomRoleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company=licensed_manufacturer(name='Custom roles fixture',slug='custom-roles-fixture',industry='Assembly')
        cls.other=licensed_manufacturer(name='Other roles fixture',slug='other-roles-fixture',industry='Assembly')
        U=get_user_model();cls.admin=U.objects.create_user(username='custom-admin');cls.worker=U.objects.create_user(username='custom-worker');cls.platform=U.objects.create_user(username='custom-platform',is_superuser=True)
        Membership.objects.create(manufacturer=cls.company,user=cls.admin,role='admin')
        cls.worker_member=Membership.objects.create(manufacturer=cls.company,user=cls.worker,role='employee')

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin);self.base='/api/workspace/custom-roles-fixture/'

    def create_role(self):
        d=self.api.get(self.base+'roles/?template=1').json()['data'];r=d['rules'];r['masters']={'read':True,'manage':True,'export':False}
        return self.api.post(self.base+'roles/',{'name':'Inventory operator','active':True,'version':0,'rules':r,'reason':'Approved inventory operator responsibilities'},format='json')

    def assign(self,role):
        return self.api.post(self.base+f'role-members/{self.worker_member.pk}/',{'role_id':role,'previous_role_id':None,'reason':'Approved employee inventory responsibilities'},format='json')

    def test_custom_role_assigned_and_real_write_validation_reached(self):
        saved=self.create_role();self.assertEqual(saved.status_code,201,saved.data);rid=saved.json()['data']['id']
        self.assertEqual(self.assign(rid).status_code,200)
        self.api.force_authenticate(self.worker)
        context=self.api.get('/api/workspace/context/').json()['data'];self.assertEqual(context['memberships'][0]['custom_role']['name'],'Inventory operator')
        self.assertTrue(context['memberships'][0]['permissions']['masters']['manage'])
        self.assertEqual(self.api.post('/api/Masters/custom-roles-fixture/items/',{},format='json').status_code,400)
        self.assertEqual(self.api.get(self.base+'roles/').status_code,403)
        self.assertEqual(self.api.get('/api/Supply/custom-roles-fixture/documents/').status_code,403)

    def test_ceiling_immediately_revokes_existing_role_without_manufacturer_override(self):
        rid=self.create_role().json()['data']['id'];self.assertEqual(self.assign(rid).status_code,200)
        rules=role_rules('admin');rules['masters']={'read':False,'manage':False,'export':False}
        self.api.force_authenticate(self.platform)
        result=self.api.post(self.base+'entitlements/',{'version':0,'rules':rules,'reason':'Approved company module access restriction'},format='json');self.assertEqual(result.status_code,200,result.data)
        self.api.force_authenticate(self.worker);self.assertEqual(self.api.get('/api/Masters/custom-roles-fixture/items/').status_code,403)
        self.api.force_authenticate(self.admin);d=self.api.get(self.base+f'roles/{rid}/').json()['data']
        d={k:d[k] for k in ['version','rules','name','active']};d['reason']='Attempted role permission expansion denied';d['rules']['masters']={'read':True,'manage':True,'export':False}
        self.assertEqual(self.api.post(self.base+f'roles/{rid}/',d,format='json').status_code,400)
        self.assertEqual(self.api.post(self.base+'entitlements/',{'version':1,'rules':role_rules('admin'),'reason':'Manufacturer must not control platform grants'},format='json').status_code,403)

    def test_stale_revision_and_duplicate_role_name(self):
        saved=self.create_role().json()['data'];self.assertEqual(self.create_role().status_code,400)
        payload={k:saved[k] for k in ['name','active','rules','version']};payload.update(version=0,reason='Attempted stale role permission revision')
        self.assertEqual(self.api.post(self.base+f"roles/{saved['id']}/",payload,format='json').status_code,409)

    def test_cross_company_role_assignment_is_rejected(self):
        saved=self.create_role().json()['data'];self.api.force_authenticate(self.platform)
        # Platform can inspect roles but cannot create company-owned ones.
        self.assertEqual(self.api.post(self.base+'roles/',{},format='json').status_code,403)
        self.api.force_authenticate(self.admin)
        self.assertEqual(self.api.get('/api/workspace/other-roles-fixture/roles/').status_code,404)
        self.assertEqual(self.api.post(self.base+f'role-members/{self.worker_member.pk}/',{'role_id':999999,'previous_role_id':None,'reason':'Foreign company role must not be assigned'},format='json').status_code,404)

    def test_deactivation_fails_closed_and_keeps_personal_security(self):
        d=self.create_role().json()['data'];self.assign(d['id']);payload={k:d[k] for k in ['version','rules','name','active']};payload.update(active=False,reason='Temporarily deactivate inventory operator access')
        self.assertEqual(self.api.post(self.base+f"roles/{d['id']}/",payload,format='json').status_code,200)
        self.api.force_authenticate(self.worker);self.assertEqual(self.api.get('/api/Masters/custom-roles-fixture/items/').status_code,403)

    def test_history_contains_role_and_assignment(self):
        rid=self.create_role().json()['data']['id'];self.assign(rid)
        rows=self.api.get(self.base+'permission-changes/').json()['data']['results'];self.assertEqual({r['kind'] for r in rows},{'role','assignment'})

    def test_restricted_postgresql_role_can_write_only_with_assigned_role(self):
        from django.db import connection, transaction, DatabaseError
        from core.tenancy import tenant_scope
        if connection.vendor != 'postgresql': self.skipTest('PostgreSQL required')
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_accountsession,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('GRANT SELECT,INSERT,UPDATE ON "ManufacturingMasters_item","ManufacturingMasters_auditevent" TO zentro_manufacturer_app')
            cursor.execute('GRANT USAGE ON SEQUENCE "ManufacturingMasters_item_id_seq","ManufacturingMasters_auditevent_id_seq" TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            saved=self.create_role();self.assertEqual(saved.status_code,201,saved.data)
            self.assertEqual(self.assign(saved.json()['data']['id']).status_code,200)
            self.api.force_authenticate(self.worker)
            result=self.api.post('/api/Masters/custom-roles-fixture/items/',{'code':'CUSTOM-ROLE-STOCK','name':'Synthetic role-controlled item','item_type':'raw','unit':'KG','supply_route':'buy','tracking':'none'},format='json')
            self.assertEqual(result.status_code,201,result.data)
            with tenant_scope(self.worker.pk,self.company.pk):
                self.assertEqual(PermissionChange.objects.count(),0)
            with tenant_scope(self.admin.pk,self.company.pk):
                with self.assertRaises(DatabaseError),transaction.atomic():
                    PermissionChange.objects.all().update(reason='Attempted immutable history rewrite')
            with tenant_scope(self.admin.pk,self.other.pk):
                from core.permission_models import ManufacturerRole
                self.assertEqual(ManufacturerRole.objects.count(),0)
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')

    def test_custom_role_cannot_delegate_company_or_financial_mutations(self):
        for module in ['permissions','settings','accounts','accounting','journals','posting','people','workplaces']:
            with self.subTest(module=module):
                d=self.api.get(self.base+'roles/?template=1').json()['data']
                d['rules'][module]={'read':True,'manage':True,'export':False}
                result=self.api.post(self.base+'roles/',{'name':'Forbidden '+module,'active':True,'version':0,'rules':d['rules'],'reason':'Test reserved administration authority rejection'},format='json')
                self.assertEqual(result.status_code,400)

    def test_stale_assignment_cannot_overwrite_recent_assignment(self):
        rid=self.create_role().json()['data']['id'];self.assertEqual(self.assign(rid).status_code,200)
        self.assertEqual(self.assign(rid).status_code,409)

    def test_permission_configuration_is_not_cached(self):
        r=self.api.get(self.base+'roles/');self.assertIn('no-store',r['Cache-Control'])
