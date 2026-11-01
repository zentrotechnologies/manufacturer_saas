from core.testing import licensed_manufacturer
import uuid
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.db import connection,transaction,DatabaseError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import ValidationError
from core.models import Manufacturer,Membership
from core.tenancy import set_context
from Commercial.models import Document,Line
from ManufacturingMasters.models import Item
from ManufacturingEngineering.models import Package,BOMLine
from ManufacturingEngineering.services import item_snapshot
from ManufacturingProduction.models import OutputReport
from ManufacturingSupply.models import Location,Balance,Movement
from ManufacturingSupply import services as stock
from .models import Pack,PackLine,Event


class PackingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=get_user_model().objects.create_user(username='packing-admin')
        cls.employee=get_user_model().objects.create_user(username='packing-employee')
        cls.other=get_user_model().objects.create_user(username='packing-other')
        cls.tenant=licensed_manufacturer(name='Factory',slug='packing-test',industry='Manufacturing')
        cls.other_tenant=licensed_manufacturer(name='Other',slug='packing-other',industry='Manufacturing')
        for user,tenant,role in [(cls.admin,cls.tenant,'admin'),(cls.employee,cls.tenant,'employee'),(cls.other,cls.other_tenant,'admin')]:Membership.objects.create(user=user,manufacturer=tenant,role=role)
        cls.raw=Item.objects.create(manufacturer=cls.tenant,code='RAW',name='Steel sheet',unit='KG',item_type='raw',supply_route='buy')
        cls.output_item=Item.objects.create(manufacturer=cls.tenant,code='COOLER',name='Industrial cooler',unit='NOS',item_type='finished',supply_route='make')
        cls.store=Location.objects.create(manufacturer=cls.tenant,code='STORE',name='Factory store')
        cls.order=Document.objects.create(manufacturer=cls.tenant,created_by=cls.admin,kind='sales_order',status='confirmed',reference='SO-PACK',customer_name='Buyer',subject='Coolers',shipping_address='Pilot delivery address')
        cls.order_line=Line.objects.create(manufacturer=cls.tenant,document=cls.order,position=1,description='Industrial cooler',unit='NOS',quantity=4)
        packages=[]
        for kind in ['standard','order']:
            p=Package.objects.create(manufacturer=cls.tenant,created_by=cls.admin,reference='PACK-BOM-'+kind,kind=kind,order_line=cls.order_line if kind=='order' else None,output_item=cls.output_item,output_snapshot=item_snapshot(cls.output_item),title='Cooler',design_required=False,design_waiver='Approved standard',customer_approval_required=False)
            BOMLine.objects.create(manufacturer=cls.tenant,package=p,position=1,item=cls.raw,item_snapshot=item_snapshot(cls.raw),quantity=2,supply_route='buy')
            for status in ['submitted','approved','released']:p.status=status;p.save()
            packages.append(p)
        stock.move_stock(cls.tenant,cls.admin,cls.raw,cls.store,'',Decimal('8'),'opening_test','PACK-OPENING','QA raw opening')
        api=APIClient();api.force_authenticate(cls.admin)
        def post(url,body):
            response=api.post(url,body,format='json')
            if response.status_code not in [200,201]:raise AssertionError(response.data)
            return response.data
        base='/api/Production/packing-test/jobs/'
        job=post(base,{'package':packages[0].pk,'title':'Packing test output','quantity':'4','due_date':str(timezone.localdate()),'output_location':cls.store.pk,'instructions':'Replenish accepted stock for the packing pilot'})
        url=base+str(job['id'])+'/'
        for action in ['submit','approve','release']:job=post(url+'actions/',{'version':job['version'],'action':action,'reason':'Packing production fixture'})
        material=job['materials'][0]['id'];balance=Balance.objects.get(item=cls.raw)
        job=post(url+f'materials/{material}/actions/',{'version':job['version'],'action':'reserve','balance':balance.pk,'quantity':'8','reason':'Reserve fixture raw stock'})
        reservation=api.get(url+f'materials/{material}/reservations/').data['results'][0]
        job=post(url+f'materials/{material}/actions/',{'version':job['version'],'action':'issue','reservation':reservation['id'],'quantity':'8','reason':'Issue fixture raw stock'})
        issue=api.get(url+'material-entries/?kind=issue').data['results'][0]
        job=post(url+'actions/',{'version':job['version'],'action':'start','reason':'Start controlled fixture'})
        job=post(url+f'materials/{material}/actions/',{'version':job['version'],'action':'consume','source_issue':issue['id'],'quantity':'8','reason':'Consume fixture raw stock'})
        job=post(url+f"operations/{job['operations'][0]['id']}/entries/",{'version':job['version'],'quantity':'4','good_quantity':'4','minutes':'60','operator_name':'QA operator'})
        job=post(url+'outputs/',{'version':job['version'],'quantity':'4','location':cls.store.pk})
        cls.report=OutputReport.objects.get(pk=job['changed_output']['id'])
        job=post(url+f'outputs/{cls.report.pk}/actions/',{'version':job['version'],'action':'inspect','accepted_quantity':'4','scrap_quantity':'0','rework_quantity':'0','inspection_notes':'Four outputs verified'})
        job=post(url+f'outputs/{cls.report.pk}/actions/',{'version':job['version'],'action':'post','reason':'Accepted fixture output'})
        post(url+'actions/',{'version':job['version'],'action':'complete','reason':'Fixture reconciled and complete'})
        cls.report.refresh_from_db();cls.balance=Balance.objects.get(item=cls.output_item)

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin);self.base='/api/Fulfilment/packing-test/packs/'

    def payload(self,quantity='2',**changes):
        values={'order':self.order.pk,'package_type':'crate','net_weight':'50','gross_weight':'55','length_cm':'120','width_cm':'80','height_cm':'100','marks':'BUYER / CASE 1','seal_number':'SEAL-1','handling_instructions':'Keep upright. Lift at marked points.',
            'lines':[{'order_line':self.order_line.pk,'output':self.report.pk,'balance':self.balance.pk,'quantity':quantity}]}
        values.update(changes);return values

    def create(self,quantity='2',expected=201,**changes):
        response=self.api.post(self.base,self.payload(quantity,**changes),format='json');self.assertEqual(response.status_code,expected,response.data);return response.data

    def action(self,pack,action,expected=200,checks=None):
        if checks is None:checks={name:True for name in ['contents_checked','protection_checked','labels_checked','measurements_checked']}
        response=self.api.post(self.base+str(pack['id'])+'/actions/',{'version':pack['version'],'action':action,'reason':'Verified packing review and physical inspection','checks':checks},format='json')
        self.assertEqual(response.status_code,expected,response.data);return response.data

    def packed(self,pack=None):return self.action(self.action(pack or self.create(),'submit'),'approve_pack')

    def test_packing_holds_stock_without_movement_and_unpacks_cleanly(self):
        before=Movement.objects.count();pack=self.packed();self.assertEqual(pack['status'],'packed')
        balance=Balance.objects.get(pk=self.balance.pk);self.assertEqual(balance.quantity,4);self.assertEqual(balance.reserved,2)
        self.assertEqual(PackLine.objects.get().held_quantity,2);self.assertEqual(Movement.objects.count(),before)
        pack=self.action(pack,'unpack');self.assertEqual(pack['status'],'draft');balance.refresh_from_db();self.assertEqual(balance.reserved,0)
        self.assertEqual(PackLine.objects.get().held_quantity,0);self.assertIsNone(pack['packed_at'])

    def test_duplicate_approval_is_idempotent(self):
        pack=self.packed();pack['version']=0;self.action(pack,'approve_pack')
        self.assertEqual(Balance.objects.get(pk=self.balance.pk).reserved,2);self.assertEqual(Event.objects.filter(action='approve_pack').count(),1)

    def test_order_and_batch_capacity_include_other_drafts(self):
        first=self.create('3');self.create('2',expected=400)
        self.action(first,'cancel');self.create('4')

    def test_rejected_plan_reopen_revalidates_capacity(self):
        first=self.action(self.action(self.create('4'),'submit'),'reject');self.create('4');self.action(first,'reopen',400)

    def test_confirmation_requires_all_physical_checks(self):
        pack=self.action(self.create(),'submit');self.action(pack,'approve_pack',400,checks={'contents_checked':True})
        self.assertEqual(Balance.objects.get(pk=self.balance.pk).reserved,0)

    def test_stale_and_frozen_package(self):
        pack=self.create();response=self.api.patch(self.base+str(pack['id'])+'/',{'version':0,'marks':'Changed'},format='json');self.assertEqual(response.status_code,409)
        pack=self.packed(pack);response=self.api.patch(self.base+str(pack['id'])+'/',{'version':pack['version'],'marks':'Changed'},format='json');self.assertEqual(response.status_code,400)
        self.action(pack,'cancel',400)

    def test_employee_read_and_cross_tenant_denial(self):
        pack=self.create();self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(self.base).data['count'],1);self.create(expected=403)
        self.api.force_authenticate(self.other);self.assertEqual(self.api.get(self.base+str(pack['id'])+'/').status_code,404)

    def test_measurements_whole_quantities_and_unknown_fields(self):
        self.create(expected=400,package_type='invalid')
        self.create(expected=400,gross_weight='49');self.create(expected=400,length_cm='0')
        self.create('1.5',expected=400);self.create(expected=400,untrusted='field')
        pack=self.create()
        response=self.api.patch(self.base+str(pack['id'])+'/',{'version':pack['version'],'lines':[{'quantity':'1'}]},format='json')
        self.assertEqual(response.status_code,400,response.data)
        self.assertEqual(PackLine.objects.get().quantity,2)

    def test_source_matching_blocks_wrong_order_and_stock(self):
        other=Document.objects.create(manufacturer=self.tenant,created_by=self.admin,kind='sales_order',status='confirmed',reference='SO-PACK-OTHER',customer_name='Other',subject='Other')
        self.create(expected=400,order=other.pk)
        values=self.payload();values['lines'][0]['balance']=Balance.objects.get(item=self.raw).pk
        response=self.api.post(self.base,values,format='json');self.assertEqual(response.status_code,400)

    def test_stock_hold_prevents_competing_store_decrement(self):
        self.packed()
        with self.assertRaises(ValidationError),transaction.atomic():stock.move_stock(self.tenant,self.admin,self.output_item,self.store,'',Decimal('-3'),'test','STEAL-HOLD','Attempt to consume packed stock')
        balance=Balance.objects.get(pk=self.balance.pk);self.assertEqual(balance.quantity,4);self.assertEqual(balance.reserved,2)

    def test_create_replay_checks_contents(self):
        key=str(uuid.uuid4());first=self.create(client_request_id=key);again=self.create(expected=200,client_request_id=key);self.assertEqual(first['id'],again['id'])
        self.create('1',expected=400,client_request_id=key)

    def test_paginated_planning_sources_and_history(self):
        pack=self.create();base='/api/Fulfilment/packing-test/planning/'
        self.assertEqual(self.api.get(base+'?kind=orders').data['count'],1)
        lines=self.api.get(base+f'?kind=order_lines&order={self.order.pk}').data;self.assertEqual(lines['results'][0]['unassigned'],'2.000')
        reports=self.api.get(base+f'?kind=outputs&order_line={self.order_line.pk}').data;self.assertEqual(reports['results'][0]['job_id'],self.report.job_id)
        self.assertEqual(self.api.get(base+f'?kind=balances&output={self.report.pk}').data['count'],1)
        self.assertEqual(self.api.get(self.base+str(pack['id'])+'/history/').data['count'],1)
        self.assertEqual(self.api.get(self.base+'?page_size=99').status_code,400)

    def test_raw_rls_and_frozen_packing_records(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL required')
        pack=self.packed()
        with connection.cursor() as cursor:
            cursor.execute('CREATE ROLE packing_test_runtime NOLOGIN')
            cursor.execute('GRANT USAGE ON SCHEMA public TO packing_test_runtime')
            cursor.execute('GRANT SELECT ON core_manufacturer,core_membership,auth_user,"Commercial_document","Commercial_line","ManufacturingMasters_item","ManufacturingProduction_outputreport","ManufacturingProduction_job","ManufacturingSupply_balance","ManufacturingSupply_location" TO packing_test_runtime')
            for name in ['pack','packline','event','attachment','numbersequence']:cursor.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON "ManufacturingFulfilment_{name}" TO packing_test_runtime')
            cursor.execute('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO packing_test_runtime')
            cursor.execute('SET LOCAL ROLE packing_test_runtime')
        set_context(None,None);self.assertEqual(Pack.objects.count(),0)
        set_context(self.admin.pk,self.tenant.pk);self.assertEqual(Pack.objects.count(),1)
        self.assertEqual(Event.objects.update(reason='Tampered'),0)
        with self.assertRaises(DatabaseError),transaction.atomic():Pack.objects.filter(pk=pack['id']).update(marks='Tampered')
        with self.assertRaises(DatabaseError),transaction.atomic():PackLine.objects.update(held_quantity=0)
        with self.assertRaises(DatabaseError),transaction.atomic():Pack.objects.filter(pk=pack['id']).update(status='draft')
        set_context(self.other.pk,self.other_tenant.pk);self.assertEqual(Pack.objects.count(),0)
        with connection.cursor() as cursor:cursor.execute('RESET ROLE')
