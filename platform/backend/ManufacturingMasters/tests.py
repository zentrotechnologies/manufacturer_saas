from core.testing import licensed_manufacturer
from django.contrib.auth import get_user_model
from django.db import connection, transaction, DatabaseError
from django.test import TestCase
from rest_framework.test import APIClient
from core.models import Manufacturer, Membership
from core.tenancy import set_context
from .models import Item, Party, AuditEvent


class MasterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=get_user_model().objects.create_user(username='masters-admin')
        cls.employee=get_user_model().objects.create_user(username='masters-employee')
        cls.other=get_user_model().objects.create_user(username='masters-other')
        cls.tenant=licensed_manufacturer(name='Factory',slug='masters-test',industry='Manufacturing')
        cls.other_tenant=licensed_manufacturer(name='Other',slug='masters-other',industry='Manufacturing')
        Membership.objects.create(user=cls.admin,manufacturer=cls.tenant,role='admin')
        Membership.objects.create(user=cls.employee,manufacturer=cls.tenant,role='employee')
        Membership.objects.create(user=cls.other,manufacturer=cls.other_tenant,role='admin')

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.base='/api/Masters/masters-test/'

    def item(self,**changes):
        payload={'code':'RM-001','name':'Steel plate','item_type':'raw','unit':'KG','supply_route':'buy','tracking':'lot','tax_percent':'18.00','reorder_level':'100.000'}
        payload.update(changes)
        return self.api.post(self.base+'items/',payload,format='json')

    def test_create_edit_archive_reactivate_and_paginated_history(self):
        response=self.item();self.assertEqual(response.status_code,201,response.data)
        row=response.data;url=self.base+'items/'+str(row['id'])+'/'
        edited=self.api.patch(url,{'version':0,'name':'Steel plate IS2062'},format='json')
        self.assertEqual(edited.status_code,200,edited.data)
        self.assertEqual(self.api.patch(url,{'version':0,'name':'Stale'},format='json').status_code,409)
        self.assertEqual(self.api.patch(url,{'version':1,'active':False},format='json').status_code,400)
        self.assertEqual(self.api.patch(url,{'version':1,'active':False,'reason':'No longer supplied'},format='json').status_code,200)
        self.assertEqual(self.api.get(self.base+'items/').data['count'],0)
        self.assertEqual(self.api.patch(url,{'version':2,'name':'Bad'},format='json').status_code,400)
        self.assertEqual(self.api.patch(url,{'version':2,'active':True,'reason':'Supplier restored'},format='json').status_code,200)
        history=self.api.get(url+'history/').data
        self.assertEqual(history['count'],4)
        self.assertEqual(history['results'][0]['action'],'reactivated')
        self.assertEqual(self.api.delete(url).status_code,405)

    def test_code_uniqueness_case_insensitive_and_permanent(self):
        row=self.item(code='rm-001').data
        self.assertEqual(row['code'],'RM-001')
        self.assertEqual(self.item(code='Rm-001').status_code,400)
        self.assertEqual(self.api.patch(self.base+'items/'+str(row['id'])+'/',{'version':0,'code':'CHANGED'},format='json').status_code,400)
        self.api.force_authenticate(self.other);self.base='/api/Masters/masters-other/'
        self.assertEqual(self.item(code='RM-001').status_code,201)

    def test_stock_identity_and_incompatible_routes_are_validated(self):
        for changes in [{'tracking':'serial','unit':'KG'},{'supply_route':'make'},{'tax_percent':'101'},{'reorder_level':'-1'},{'hsn_code':'ABC'},{'item_type':'service','tracking':'lot'}]:
            with self.subTest(changes=changes): self.assertEqual(self.item(**changes).status_code,400)
        row=self.item().data;url=self.base+'items/'+str(row['id'])+'/'
        for field,value in [('unit','NOS'),('tracking','none'),('item_type','made')]:
            self.assertEqual(self.api.patch(url,{'version':0,field:value},format='json').status_code,400)
        self.assertEqual(Item.objects.count(),1)

    def test_party_contact_address_and_tax_validation(self):
        payload={'code':'V-001','name':'Supplier','kind':'vendor','email':'supplier@example.com','billing_address':'Pune warehouse','credit_days':30}
        response=self.api.post(self.base+'parties/',payload,format='json')
        self.assertEqual(response.status_code,201,response.data)
        url=self.base+'parties/'+str(response.data['id'])+'/'
        for changes in [{'email':'bad'},{'phone':'abc'},{'gstin':'notgst'},{'credit_days':366},{'billing_address':''},{'email':'','phone':''}]:
            with self.subTest(changes=changes):self.assertEqual(self.api.patch(url,{'version':0,**changes},format='json').status_code,400)
        self.assertEqual(self.api.get(self.base+'parties/?category=vendor').data['count'],1)
        self.assertEqual(self.api.get(self.base+'parties/?category=customer').data['count'],0)

    def test_employee_read_only_and_other_tenant_denied(self):
        row=self.item().data;url=self.base+'items/'+str(row['id'])+'/'
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(url).status_code,200)
        self.assertEqual(self.item(code='RM-002').status_code,403)
        self.assertEqual(self.api.patch(url,{'version':0,'name':'Forbidden'},format='json').status_code,403)
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.get(url).status_code,404)
        self.assertEqual(self.api.get('/api/Masters/masters-other/items/'+str(row['id'])+'/').status_code,404)
        self.api.force_authenticate(user=None)
        self.assertIn(self.api.get(url).status_code,[401,403])

    def test_input_pagination_and_audit_protection(self):
        row=self.item().data
        for query in ['page_size=100','active=invalid','page=0']:
            self.assertEqual(self.api.get(self.base+'items/?'+query).status_code,400)
        self.assertEqual(self.item(code='OTHER',manufacturer=self.other_tenant.pk).status_code,400)
        self.assertEqual(self.api.patch(self.base+'items/'+str(row['id'])+'/history/',{'version':0},format='json').status_code,403)
        self.assertEqual(AuditEvent.objects.count(),1)

    def test_runtime_role_rls_and_append_only_audit(self):
        if connection.vendor!='postgresql': self.skipTest('PostgreSQL required')
        self.item()
        with connection.cursor() as cursor:
            cursor.execute('CREATE ROLE masters_test_runtime NOLOGIN')
            cursor.execute('GRANT USAGE ON SCHEMA public TO masters_test_runtime')
            cursor.execute('GRANT SELECT ON core_manufacturer,core_membership,auth_user,core_manufacturerrole,core_manufacturerentitlement TO masters_test_runtime')
            cursor.execute('GRANT SELECT,INSERT,UPDATE,DELETE ON "ManufacturingMasters_item","ManufacturingMasters_party","ManufacturingMasters_auditevent" TO masters_test_runtime')
            cursor.execute('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO masters_test_runtime')
            cursor.execute('SET LOCAL ROLE masters_test_runtime')
        set_context(None,None)
        self.assertEqual(Item.objects.count(),0)
        set_context(self.admin.pk,self.tenant.pk)
        self.assertEqual(Item.objects.count(),1)
        self.assertEqual(AuditEvent.objects.update(reason='tampered'),0)
        set_context(self.other.pk,self.other_tenant.pk)
        self.assertEqual(Item.objects.count(),0)
        with self.assertRaises(DatabaseError), transaction.atomic():
            Item.objects.create(manufacturer=self.tenant,code='CROSS',name='Cross',unit='KG',item_type='raw',supply_route='buy')
        set_context(self.employee.pk,self.tenant.pk)
        self.assertEqual(Item.objects.update(name='Forbidden'),0)
        with connection.cursor() as cursor: cursor.execute('RESET ROLE')
