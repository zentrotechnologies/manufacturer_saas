from core.testing import licensed_manufacturer
import uuid
from decimal import Decimal
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.db import connection,transaction,DatabaseError
from django.test import TestCase,TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient
from core.models import Manufacturer,Membership
from core.tenancy import set_context
from ManufacturingMasters.models import Item
from ManufacturingEngineering.models import Package,BOMLine
from ManufacturingEngineering.services import item_snapshot
from ManufacturingSupply.models import Location,Balance,Movement
from .models import Job,Material,Reservation,MaterialEntry,OperationEntry,OutputReport,Event


class ProductionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=get_user_model().objects.create_user(username='production-admin')
        cls.employee=get_user_model().objects.create_user(username='production-employee')
        cls.other=get_user_model().objects.create_user(username='production-other')
        cls.tenant=licensed_manufacturer(name='Factory',slug='production-test',industry='Manufacturing')
        cls.other_tenant=licensed_manufacturer(name='Other',slug='production-other',industry='Manufacturing')
        for user,tenant,role in [(cls.admin,cls.tenant,'admin'),(cls.employee,cls.tenant,'employee'),(cls.other,cls.other_tenant,'admin')]:Membership.objects.create(user=user,manufacturer=tenant,role=role)
        cls.raw=Item.objects.create(manufacturer=cls.tenant,code='PROD-RAW',name='Steel sheet',unit='KG',item_type='raw',supply_route='buy')
        cls.output=Item.objects.create(manufacturer=cls.tenant,code='PROD-OUT',name='Cooler',unit='NOS',item_type='finished',supply_route='make')
        cls.raw_store=Location.objects.create(manufacturer=cls.tenant,code='RAW',name='Raw store')
        cls.fg_store=Location.objects.create(manufacturer=cls.tenant,code='FG',name='Finished store')
        cls.package=cls.make_package(cls.output,cls.raw,'2')

    @classmethod
    def make_package(cls,output,component,quantity,scrap=0,child=None,order_line=None,operation=''):
        package=Package.objects.create(manufacturer=cls.tenant,created_by=cls.admin,kind='order' if order_line else 'standard',
            order_line=order_line,output_item=output,output_snapshot=item_snapshot(output),reference='PROD-BOM-'+uuid.uuid4().hex[:8],
            title=output.name,variant=uuid.uuid4().hex[:8],design_required=False,design_waiver='Approved standard',customer_approval_required=False)
        BOMLine.objects.create(manufacturer=cls.tenant,package=package,position=1,item=component,item_snapshot=item_snapshot(component),
            quantity=Decimal(quantity),scrap_percent=scrap,supply_route='make' if child else 'buy',child_bom=child,operation=operation)
        for status in ['submitted','approved','released']:package.status=status;package.save()
        return package

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.base='/api/Production/production-test/jobs/'
        self.open_stock(self.raw,20)

    def open_stock(self,item,quantity,location=None,lot=''):
        base='/api/Supply/production-test/documents/'
        response=self.api.post(base,{'kind':'adjustment','to_location':(location or self.raw_store).pk,'notes':'Controlled opening balance for production testing',
            'lines':[{'item':item.pk,'quantity':str(quantity),'lot':lot}]},format='json')
        self.assertEqual(response.status_code,201,response.data);document=response.data
        for action in ['submit','approve','post']:
            response=self.api.post(base+str(document['id'])+'/actions/',{'version':document['version'],'action':action,'reason':'Opening balance verification'},format='json')
            self.assertEqual(response.status_code,200,response.data);document=response.data

    def create(self,expected=201,**changes):
        payload={'package':self.package.pk,'title':'Cooler manufacturing','quantity':'2','planned_start':str(timezone.localdate()),
            'due_date':str(timezone.localdate()+timedelta(days=7)),'output_location':self.fg_store.pk,'instructions':'Replenish stock using the approved manufacturing method.'}
        payload.update(changes);response=self.api.post(self.base,payload,format='json');self.assertEqual(response.status_code,expected,response.data);return response.data

    def action(self,job,action,expected=200,reason='Reviewed manufacturing action'):
        response=self.api.post(self.base+str(job['id'])+'/actions/',{'version':job['version'],'action':action,'reason':reason},format='json')
        self.assertEqual(response.status_code,expected,response.data);return response.data

    def released(self,job=None):
        job=job or self.create()
        for action in ['submit','approve','release']:job=self.action(job,action)
        return job

    def mat(self,job,action,quantity,expected=200,**changes):
        material=job['materials'][0]
        payload={'version':job['version'],'action':action,'quantity':str(quantity),'reason':'Recorded manufacturing material action','client_request_id':str(uuid.uuid4())}
        payload.update(changes)
        response=self.api.post(self.base+str(job['id'])+'/materials/'+str(material['id'])+'/actions/',payload,format='json')
        self.assertEqual(response.status_code,expected,response.data);return response.data

    def reserve_issue(self,job,quantity,expected=200):
        balance=Balance.objects.get(manufacturer=self.tenant,item_id=job['materials'][0]['item'],location=self.raw_store)
        job=self.mat(job,'reserve',quantity,balance=balance.pk,expected=expected)
        if expected!=200:return job
        reservation=self.api.get(self.base+str(job['id'])+'/materials/'+str(job['materials'][0]['id'])+'/reservations/').data['results'][0]
        job=self.mat(job,'issue',quantity,reservation=reservation['id'])
        issue=self.api.get(self.base+str(job['id'])+'/material-entries/?kind=issue').data['results'][0]
        return job,issue

    def operation(self,job,quantity='2',good='2',expected=200,index=0,**changes):
        values={'version':job['version'],'quantity':quantity,'good_quantity':good,'minutes':'60','operator_name':'Factory operator','notes':'Verified production operation','kind':'production'}
        values.update(changes)
        response=self.api.post(self.base+str(job['id'])+'/operations/'+str(job['operations'][index]['id'])+'/entries/',values,format='json')
        self.assertEqual(response.status_code,expected,response.data);return response.data

    def output_report(self,job,quantity='2',expected=201,**changes):
        values={'version':job['version'],'quantity':quantity,'location':self.fg_store.pk,'lot':''};values.update(changes)
        response=self.api.post(self.base+str(job['id'])+'/outputs/',values,format='json');self.assertEqual(response.status_code,expected,response.data)
        return response.data

    def inspect_post(self,job,accepted='2',scrap='0',rework='0'):
        report=job['changed_output'];url=self.base+str(job['id'])+'/outputs/'+str(report['id'])+'/actions/'
        response=self.api.post(url,{'version':job['version'],'action':'inspect','accepted_quantity':accepted,'scrap_quantity':scrap,'rework_quantity':rework,'inspection_notes':'Quality inspection and disposition verified'},format='json')
        self.assertEqual(response.status_code,200,response.data);job=response.data
        response=self.api.post(url,{'version':job['version'],'action':'post','reason':'Quality-authorized finished receipt'},format='json')
        self.assertEqual(response.status_code,200,response.data);return response.data

    def prepared(self,job=None,quantity='4'):
        job,issue=self.reserve_issue(self.released(job),quantity)
        job=self.action(job,'start');job=self.mat(job,'consume',quantity,source_issue=issue['id'])
        return job

    def test_full_job_reservation_issue_consumption_quality_and_finished_receipt(self):
        job=self.prepared();self.assertEqual(Balance.objects.get(item=self.raw).quantity,16)
        self.assertFalse(Balance.objects.filter(item=self.output).exists())
        job=self.operation(job);job=self.inspect_post(self.output_report(job))
        self.assertEqual(Balance.objects.get(item=self.output).quantity,2)
        self.assertEqual(Reservation.objects.get().remaining,0)
        job=self.action(job,'complete');self.assertEqual(job['status'],'completed')
        job=self.action(job,'close');self.assertEqual(job['status'],'closed')
        for balance in Balance.objects.all():self.assertEqual(balance.quantity,sum(balance.movements.values_list('quantity',flat=True),Decimal('0')))
        report=OutputReport.objects.get()
        response=self.api.post(self.base+str(job['id'])+'/outputs/'+str(report.pk)+'/actions/',{'version':0,'action':'post','reason':'retry'},format='json')
        self.assertEqual(response.status_code,200);self.assertEqual(Balance.objects.get(item=self.output).quantity,2)

    def test_reserved_stock_cannot_be_stolen_and_can_be_released(self):
        first=self.released(self.create(quantity='6'));second=self.released(self.create(quantity='6'))
        balance=Balance.objects.get(item=self.raw)
        first=self.mat(first,'reserve','12',balance=balance.pk)
        self.mat(second,'reserve','12',balance=balance.pk,expected=400)
        reservation=Reservation.objects.get(material__job_id=first['id'])
        first=self.mat(first,'release','4',reservation=reservation.pk)
        second=self.mat(second,'reserve','12',balance=balance.pk)
        balance.refresh_from_db();self.assertEqual(balance.reserved,20)
        self.assertEqual(balance.reserved,sum(Reservation.objects.values_list('remaining',flat=True),Decimal('0')))
        self.action(first,'cancel',400)

    def test_return_unused_wip_preserves_material_and_stock_reconciliation(self):
        package=self.make_package(self.output,self.raw,'2',scrap=25)
        job,issue=self.reserve_issue(self.released(self.create(package=package.pk)),'5')
        job=self.action(job,'start');job=self.mat(job,'consume','4',source_issue=issue['id'])
        job=self.mat(job,'return','1',source_issue=issue['id'],location=self.raw_store.pk)
        self.assertEqual(Balance.objects.get(item=self.raw).quantity,16)
        self.assertEqual(job['materials'][0]['wip'],'0.000')
        self.mat(job,'return','1',source_issue=issue['id'],location=self.raw_store.pk,expected=400)
        self.action(self.inspect_post(self.output_report(self.operation(job))),'complete')

    def test_quality_rework_does_not_double_count_output_or_material(self):
        job=self.operation(self.prepared())
        job=self.inspect_post(self.output_report(job),accepted='1',rework='1')
        parent=job['changed_output']['id'];self.assertEqual(Balance.objects.get(item=self.output).quantity,1)
        self.action(job,'complete',400)
        self.output_report(job,quantity='1',parent=parent,expected=400)
        job=self.operation(job,quantity='1',good='1',kind='rework',source_output=parent)
        job=self.inspect_post(self.output_report(job,quantity='1',parent=parent),accepted='1')
        self.assertEqual(Balance.objects.get(item=self.output).quantity,2)
        self.assertEqual(job['rework_open'],'0.000')
        self.action(job,'complete');self.assertEqual(Balance.objects.get(item=self.raw).quantity,16)

    def test_output_requires_operations_and_actual_consumption(self):
        job,issue=self.reserve_issue(self.released(),'4');job=self.action(job,'start')
        self.output_report(job,expected=400)
        job=self.operation(job);self.output_report(job,expected=400)
        job=self.mat(job,'consume','4',source_issue=issue['id'])
        report=self.output_report(job)
        response=self.api.post(self.base+str(job['id'])+'/outputs/'+str(report['changed_output']['id'])+'/actions/',
            {'version':report['version'],'action':'inspect','accepted_quantity':'2','scrap_quantity':'1','rework_quantity':'0','inspection_notes':'Invalid total'},format='json')
        self.assertEqual(response.status_code,400)
        self.assertFalse(Balance.objects.filter(item=self.output).exists())

    def test_short_completion_records_unproduced_quantity_without_fake_scrap(self):
        job,issue=self.reserve_issue(self.released(),'4');job=self.action(job,'start')
        job=self.mat(job,'consume','2',source_issue=issue['id'])
        job=self.mat(job,'return','2',source_issue=issue['id'],location=self.raw_store.pk)
        job=self.operation(job,quantity='1',good='1')
        job=self.inspect_post(self.output_report(job,quantity='1'),accepted='1')
        self.action(job,'complete',400)
        job=self.action(job,'short_complete',reason='Stop the remaining unstarted unit after a planning change.')
        self.assertEqual(job['status'],'completed');self.assertEqual(job['unproduced_quantity'],'1.000')
        self.assertEqual(job['quality_scrap'],'0.000');self.assertEqual(job['operation_scrap'],'0.000')

    def test_operation_sequence_and_scrap_affect_material_usage_by_stage(self):
        job=self.create(operations=[{'name':'Cutting'},{'name':'Assembly'}]);job=self.released(job)
        job,issue=self.reserve_issue(job,'4');job=self.action(job,'start')
        self.operation(job,index=1,expected=400)
        job=self.operation(job,quantity='2',good='1',index=0)
        job=self.operation(job,quantity='1',good='1',index=1)
        # The material was assigned to final assembly, so upstream scrap needs no extra assembly component.
        job=self.mat(job,'consume','2',source_issue=issue['id'])
        job=self.mat(job,'return','2',source_issue=issue['id'],location=self.raw_store.pk)
        job=self.inspect_post(self.output_report(job,quantity='1'),accepted='1')
        completed=self.action(job,'complete');self.assertEqual(completed['operation_scrap'],'1.000')

    def test_issue_variance_requires_explicit_authorization(self):
        job=self.released();balance=Balance.objects.get(item=self.raw)
        self.mat(job,'reserve','5',balance=balance.pk,expected=400)
        job=self.mat(job,'reserve','5',balance=balance.pk,variance_authorized=True,reason='Approved additional sheet required for setup trial and cutting losses.')
        reservation=Reservation.objects.get(material__job_id=job['id'])
        job=self.mat(job,'issue','5',reservation=reservation.pk)
        job=self.action(job,'start')
        self.mat(job,'consume','5',source_issue=MaterialEntry.objects.get(job_id=job['id'],kind='issue').pk,expected=400)

    def test_cancel_and_stale_or_cross_tenant_actions_are_safe(self):
        job=self.released();self.action(job,'start',400)
        response=self.api.patch(self.base+str(job['id'])+'/',{'version':job['version'],'quantity':'99'},format='json');self.assertEqual(response.status_code,400)
        response=self.api.post(self.base+str(job['id'])+'/actions/',{'version':999,'action':'start','reason':'Stale'},format='json');self.assertEqual(response.status_code,409)
        self.api.force_authenticate(self.employee);self.assertEqual(self.api.get(self.base).status_code,200)
        self.assertEqual(self.api.post(self.base,{},format='json').status_code,403)
        self.api.force_authenticate(self.other);self.assertEqual(self.api.get(self.base+str(job['id'])+'/').status_code,404)
        self.api.force_authenticate(self.admin);self.assertEqual(self.action(job,'cancel')['status'],'cancelled')

    def test_parent_child_make_jobs_use_stock_once(self):
        frame=Item.objects.create(manufacturer=self.tenant,code='FRAME',name='Made frame',unit='NOS',item_type='subassembly',supply_route='make')
        child_bom=self.make_package(frame,self.raw,'2')
        parent_bom=self.make_package(self.output,frame,'1',child=child_bom)
        parent=self.released(self.create(package=parent_bom.pk,quantity='1'))
        child=self.create(package=child_bom.pk,parent_material=parent['materials'][0]['id'],quantity='1')
        child=self.prepared(child,quantity='2');child=self.operation(child,quantity='1',good='1')
        child=self.action(self.inspect_post(self.output_report(child,quantity='1'),accepted='1'),'complete')
        self.assertEqual(Balance.objects.get(item=frame).quantity,1)
        # Parent reserves the newly produced frame from finished stock.
        balance=Balance.objects.get(item=frame)
        parent=self.mat(parent,'reserve','1',balance=balance.pk)
        reservation=Reservation.objects.get(material__job_id=parent['id'])
        parent=self.mat(parent,'issue','1',reservation=reservation.pk);parent=self.action(parent,'start')
        issue=MaterialEntry.objects.get(job_id=parent['id'],kind='issue')
        parent=self.mat(parent,'consume','1',source_issue=issue.pk)
        parent=self.operation(parent,quantity='1',good='1');self.action(self.inspect_post(self.output_report(parent,quantity='1'),accepted='1'),'complete')
        self.assertEqual(Balance.objects.get(item=self.raw).quantity,18)
        self.assertEqual(Balance.objects.get(item=frame).quantity,0)
        self.assertEqual(Balance.objects.get(item=self.output).quantity,1)

    def test_material_action_replay_never_reserves_twice(self):
        job=self.released();material=job['materials'][0];balance=Balance.objects.get(item=self.raw)
        values={'version':job['version'],'action':'reserve','balance':balance.pk,'quantity':'4','reason':'Allocation replay test','client_request_id':str(uuid.uuid4())}
        url=self.base+str(job['id'])+'/materials/'+str(material['id'])+'/actions/'
        first=self.api.post(url,values,format='json');self.assertEqual(first.status_code,200,first.data)
        second=self.api.post(url,values,format='json');self.assertEqual(second.status_code,200)
        balance.refresh_from_db();self.assertEqual(balance.reserved,4);self.assertEqual(Reservation.objects.count(),1)
        self.assertEqual(self.api.get(self.base+'?page_size=100').status_code,400)
        self.assertEqual(self.api.get('/api/Production/production-test/planning/').status_code,200)

    def test_raw_material_scrap_is_not_decremented_twice(self):
        package=self.make_package(self.output,self.raw,'2',scrap=25)
        job,issue=self.reserve_issue(self.released(self.create(package=package.pk)),'5')
        job=self.action(job,'start');job=self.mat(job,'consume','4',source_issue=issue['id'])
        movements=Movement.objects.count()
        job=self.mat(job,'scrap','1',source_issue=issue['id'],reason='Recorded setup offcut from material already issued to WIP.')
        self.assertEqual(Movement.objects.count(),movements)
        self.assertEqual(Balance.objects.get(item=self.raw).quantity,15)
        self.action(self.inspect_post(self.output_report(self.operation(job))),'complete')

    def test_order_plan_capacity_allows_replacement_only_for_scrapped_output(self):
        from Commercial.models import Document as Sale,Line as SaleLine
        sale=Sale.objects.create(manufacturer=self.tenant,created_by=self.admin,kind='sales_order',status='confirmed',reference='PRODUCTION-SO',customer_name='Buyer',subject='Cooler')
        line=SaleLine.objects.create(manufacturer=self.tenant,document=sale,position=1,description='Cooler',unit='NOS',quantity=2)
        package=self.make_package(self.output,self.raw,'2',order_line=line)
        job=self.create(package=package.pk)
        self.create(package=package.pk,quantity='1',expected=400)
        job=self.operation(self.prepared(job))
        job=self.inspect_post(self.output_report(job),accepted='1',scrap='1')
        self.action(job,'complete')
        self.assertEqual(self.create(package=package.pk,quantity='1')['quantity'],'1.000')
        self.create(package=package.pk,quantity='1',expected=400)

    def test_serial_finished_output_preserves_unique_identity(self):
        serial_output=Item.objects.create(manufacturer=self.tenant,code='SERIAL-COOLER',name='Serialized cooler',unit='NOS',item_type='finished',supply_route='make',tracking='serial')
        package=self.make_package(serial_output,self.raw,'2')
        job=self.prepared(self.create(package=package.pk,quantity='1'),quantity='2');job=self.operation(job,quantity='1',good='1')
        self.inspect_post(self.output_report(job,quantity='1',lot='SN-001'),accepted='1')
        other=self.prepared(self.create(package=package.pk,quantity='1'),quantity='2');other=self.operation(other,quantity='1',good='1')
        self.output_report(other,quantity='1',lot='SN-001',expected=400)
        self.assertEqual(Balance.objects.get(item=serial_output,lot='SN-001').quantity,1)

    def test_raw_production_rls_and_frozen_history(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL required')
        job=self.action(self.inspect_post(self.output_report(self.operation(self.prepared()))),'complete')
        with connection.cursor() as cursor:
            cursor.execute('CREATE ROLE production_test_runtime NOLOGIN')
            cursor.execute('GRANT USAGE ON SCHEMA public TO production_test_runtime')
            cursor.execute('GRANT SELECT ON core_manufacturer,core_membership,auth_user,"ManufacturingMasters_item","ManufacturingEngineering_package","ManufacturingEngineering_bomline","ManufacturingSupply_balance","ManufacturingSupply_location","ManufacturingSupply_movement" TO production_test_runtime')
            for table in ['job','material','operation','reservation','materialentry','operationentry','outputreport','event','attachment','numbersequence']:
                cursor.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON "ManufacturingProduction_{table}" TO production_test_runtime')
            cursor.execute('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO production_test_runtime')
            cursor.execute('SET LOCAL ROLE production_test_runtime')
        set_context(None,None);self.assertEqual(Job.objects.count(),0)
        set_context(self.admin.pk,self.tenant.pk);self.assertEqual(Job.objects.count(),1)
        self.assertEqual(MaterialEntry.objects.update(reason='Tampered'),0)
        self.assertEqual(OperationEntry.objects.update(notes='Tampered'),0)
        self.assertEqual(Event.objects.update(reason='Tampered'),0)
        self.assertEqual(Reservation.objects.update(remaining=99),0)
        with self.assertRaises(DatabaseError),transaction.atomic():Job.objects.filter(pk=job['id']).update(quantity=999)
        with self.assertRaises(DatabaseError),transaction.atomic():Job.objects.filter(pk=job['id']).update(status='draft')
        set_context(self.other.pk,self.other_tenant.pk);self.assertEqual(Job.objects.count(),0)
        with self.assertRaises(DatabaseError),transaction.atomic():
            Job.objects.create(manufacturer=self.other_tenant,created_by=self.other,reference='CROSS',package=self.package,output_item=self.output,
                title='Cross',quantity=1,due_date=timezone.localdate(),output_location=self.fg_store)
            with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        with connection.cursor() as cursor:cursor.execute('RESET ROLE')


class ProductionReservationConcurrencyTests(TransactionTestCase):
    def test_competing_jobs_cannot_reserve_the_same_stock(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL concurrency required')
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections,connections
        from core.tenancy import tenant_scope
        from ManufacturingSupply import services as stock
        user=get_user_model().objects.create_user(username='production-race-admin')
        tenant=licensed_manufacturer(name='Race factory',slug='production-race',industry='Engineering')
        Membership.objects.create(manufacturer=tenant,user=user,role='admin')
        raw=Item.objects.create(manufacturer=tenant,code='RAW',name='Raw',unit='KG',item_type='raw',supply_route='buy')
        output=Item.objects.create(manufacturer=tenant,code='OUTPUT',name='Output',unit='NOS',item_type='finished',supply_route='make')
        location=Location.objects.create(manufacturer=tenant,code='STORE',name='Store')
        package=Package.objects.create(manufacturer=tenant,created_by=user,reference='RACE-BOM',kind='standard',output_item=output,
            output_snapshot=item_snapshot(output),title='Race product',design_required=False,design_waiver='Standard',customer_approval_required=False)
        BOMLine.objects.create(manufacturer=tenant,package=package,position=1,item=raw,item_snapshot=item_snapshot(raw),quantity=2,supply_route='buy')
        for status in ['submitted','approved','released']:package.status=status;package.save()
        with tenant_scope(user.pk,tenant.pk):stock.move_stock(tenant,user,raw,location,'',Decimal('10'),'opening_test','RACE-OPENING','Isolated race test opening stock')
        api=APIClient();api.force_authenticate(user);base='/api/Production/production-race/jobs/'
        jobs=[]
        for _ in range(2):
            response=api.post(base,{'package':package.pk,'title':'Competing job','quantity':'4','due_date':str(timezone.localdate()+timedelta(days=7)),
                'output_location':location.pk,'instructions':'Stock replenishment race verification'},format='json')
            self.assertEqual(response.status_code,201,response.data);job=response.data
            for action in ['submit','approve','release']:
                response=api.post(base+str(job['id'])+'/actions/',{'version':job['version'],'action':action,'reason':'Approved test plan'},format='json')
                self.assertEqual(response.status_code,200,response.data);job=response.data
            jobs.append(job)
        balance=Balance.objects.get(manufacturer=tenant,item=raw);barrier=Barrier(2)
        def worker(job):
            close_old_connections()
            try:
                client=APIClient();client.force_authenticate(user)
                barrier.wait(timeout=15)
                response=client.post(base+str(job['id'])+'/materials/'+str(job['materials'][0]['id'])+'/actions/',
                    {'version':job['version'],'action':'reserve','balance':balance.pk,'quantity':'8','reason':'Concurrent stock allocation','client_request_id':str(uuid.uuid4())},format='json')
                return response.status_code
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(worker,jobs))
        self.assertEqual(sorted(results),[200,400])
        balance.refresh_from_db();self.assertEqual(balance.quantity,10);self.assertEqual(balance.reserved,8)
        self.assertEqual(Reservation.objects.filter(material__job__manufacturer=tenant).count(),1)
