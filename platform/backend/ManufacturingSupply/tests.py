from core.testing import licensed_manufacturer
import uuid
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.db import connection,transaction,DatabaseError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from core.models import Manufacturer,Membership,WorkOrder
from core.tenancy import set_context
from ManufacturingMasters.models import Item,Party
from ManufacturingEngineering.models import Package,BOMLine
from ManufacturingEngineering.services import item_snapshot
from .models import Document,Line,Location,Balance,Movement,Event
from .serializers import DocumentInput,LineInput
from . import services


class SupplyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.admin=User.objects.create_user(username='supply-admin')
        cls.employee=User.objects.create_user(username='supply-employee')
        cls.other=User.objects.create_user(username='supply-other')
        cls.tenant=licensed_manufacturer(name='Factory',slug='supply-test',industry='Manufacturing')
        cls.other_tenant=licensed_manufacturer(name='Other',slug='supply-other',industry='Manufacturing')
        for user,tenant,role in [(cls.admin,cls.tenant,'admin'),(cls.employee,cls.tenant,'employee'),(cls.other,cls.other_tenant,'admin')]:Membership.objects.create(user=user,manufacturer=tenant,role=role)
        cls.item=Item.objects.create(manufacturer=cls.tenant,code='SHEET',name='Steel sheet',item_type='raw',unit='KG',supply_route='buy')
        cls.serial=Item.objects.create(manufacturer=cls.tenant,code='MOTOR',name='Motor',item_type='purchased',unit='NOS',supply_route='buy',tracking='serial')
        cls.lot_item=Item.objects.create(manufacturer=cls.tenant,code='BATCH',name='Batch resin',item_type='raw',unit='KG',supply_route='buy',tracking='lot')
        cls.vendor=Party.objects.create(manufacturer=cls.tenant,code='VENDOR',name='Supplier',kind='vendor',email='supplier@example.com',billing_address='Supplier address')
        cls.location=Location.objects.create(manufacturer=cls.tenant,code='RAW',name='Raw store')
        cls.destination=Location.objects.create(manufacturer=cls.tenant,code='LINE',name='Line-side store')

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.base='/api/Supply/supply-test/documents/'

    def create(self,kind,expected=201,**changes):
        payload={'kind':kind,'expected_date':str(timezone.localdate()+timedelta(days=7)),'notes':'Material replenishment / controlled test','lines':[]}
        payload.update(changes)
        result=self.api.post(self.base,payload,format='json');self.assertEqual(result.status_code,expected,result.data)
        return result.data

    def action(self,doc,action,expected=200,reason='Reviewed / vendor reference'):
        response=self.api.post(self.base+str(doc['id'])+'/actions/',{'version':doc['version'],'action':action,'reason':reason},format='json')
        self.assertEqual(response.status_code,expected,response.data);return response.data

    def edit(self,doc,**changes):
        values={field:doc[field] for field in DocumentInput.Meta.fields if field in doc}
        values['lines']=[{field:line[field] for field in LineInput().fields if field in line} for line in doc['lines']]
        values.update(changes);values['version']=doc['version']
        response=self.api.patch(self.base+str(doc['id'])+'/',values,format='json')
        self.assertEqual(response.status_code,200,response.data);return response.data

    def approve(self,doc):return self.action(self.action(doc,'submit'),'approve')

    def purchase(self,quantity='10',item=None):
        item=item or self.item
        doc=self.create('purchase',vendor=self.vendor.pk,payment_terms='30 days',delivery_terms='Delivered to RAW store',
            lines=[{'item':item.pk,'quantity':quantity,'unit_price':'100','tax_percent':'18'}])
        return self.action(self.approve(doc),'issue')

    def receipt(self,purchase,quantity='10',accepted='10',lot='',notes='Inspected',expected=201):
        return self.create('receipt',source=purchase['id'],to_location=self.location.pk,external_reference='DN-001',
            lines=[{'item':purchase['lines'][0]['item'],'source_line':purchase['lines'][0]['id'],'quantity':quantity,'accepted_quantity':accepted,'lot':lot,'notes':notes}],expected=expected)

    def posted_receipt(self,purchase,**changes):return self.action(self.approve(self.receipt(purchase,**changes)),'post')

    def adjustment(self,quantity='10',direction='increase',item=None,lot=''):
        return self.create('adjustment',to_location=self.location.pk,adjustment_direction=direction,
            lines=[{'item':(item or self.item).pk,'quantity':quantity,'lot':lot}])

    def test_purchase_order_does_not_move_stock_and_receipt_posts_once(self):
        po=self.purchase();self.assertEqual(Balance.objects.count(),0)
        self.assertEqual(Decimal(po['total_amount']),Decimal('1180'))
        receipt=self.receipt(po);self.assertEqual(Balance.objects.count(),0)
        approved=self.approve(receipt);self.assertEqual(Balance.objects.count(),0)
        posted=self.action(approved,'post')
        self.assertEqual(Balance.objects.get().quantity,Decimal('10'))
        self.assertEqual(Movement.objects.count(),1)
        self.action(posted,'post')
        self.assertEqual(Movement.objects.count(),1)
        self.assertEqual(Document.objects.get(pk=po['id']).status,'closed')

    def test_partial_receipt_rejection_replacement_and_no_overreceipt(self):
        po=self.purchase()
        first=self.posted_receipt(po,quantity='10',accepted='8',notes='Two rejected due to damage')
        self.assertEqual(Balance.objects.get().quantity,8)
        self.assertEqual(Document.objects.get(pk=po['id']).status,'issued')
        self.receipt(po,quantity='3',accepted='3',expected=400)
        self.posted_receipt(po,quantity='2',accepted='2')
        self.assertEqual(Balance.objects.get().quantity,10)
        self.assertEqual(Document.objects.get(pk=po['id']).status,'closed')
        self.assertEqual(Decimal(first['total_amount']),Decimal('944'))

    def test_vendor_return_reduces_only_accepted_stock_and_reopens_po(self):
        po=self.purchase();receipt=self.posted_receipt(po)
        returned=self.create('return',source=receipt['id'],from_location=self.location.pk,external_reference='RETURN-001',lines=[{'item':self.item.pk,'source_line':receipt['lines'][0]['id'],'quantity':'2','return_bucket':'accepted','notes':'Manufacturing defect'}])
        self.action(self.approve(returned),'post')
        self.assertEqual(Balance.objects.get().quantity,8)
        self.assertEqual(Document.objects.get(pk=po['id']).status,'issued')
        self.create('return',expected=400,source=receipt['id'],from_location=self.location.pk,lines=[{'item':self.item.pk,'source_line':receipt['lines'][0]['id'],'quantity':'9','return_bucket':'accepted','notes':'Too many'}])

    def test_rejected_goods_return_does_not_change_owned_stock(self):
        po=self.purchase();receipt=self.posted_receipt(po,quantity='10',accepted='8',notes='Two rejected')
        returned=self.create('return',source=receipt['id'],from_location=self.location.pk,external_reference='RETURN-REJECT',lines=[{'item':self.item.pk,'source_line':receipt['lines'][0]['id'],'quantity':'2','return_bucket':'rejected','notes':'Return damaged vendor-owned goods'}])
        posted=self.action(self.approve(returned),'post')
        self.assertEqual(Balance.objects.get().quantity,8)
        self.assertEqual(Movement.objects.count(),1)
        self.assertEqual(Decimal(posted['total_amount']),0)

    def test_adjustment_transfer_negative_stock_and_ledger_reconciliation(self):
        self.action(self.approve(self.adjustment()),'post')
        transfer=self.create('transfer',from_location=self.location.pk,to_location=self.destination.pk,
            lines=[{'item':self.item.pk,'quantity':'4'}])
        self.action(self.approve(transfer),'post')
        self.assertEqual(Balance.objects.get(location=self.location).quantity,6)
        self.assertEqual(Balance.objects.get(location=self.destination).quantity,4)
        decrease=self.approve(self.adjustment(quantity='7',direction='decrease'))
        self.action(decrease,'post',400)
        self.assertEqual(Document.objects.get(pk=decrease['id']).status,'approved')
        self.assertEqual(Movement.objects.count(),3)
        for balance in Balance.objects.all():self.assertEqual(balance.quantity,sum(balance.movements.values_list('quantity',flat=True),Decimal('0')))

    def test_serial_and_lot_requirements_duplicate_serial_transfer(self):
        self.create('adjustment',expected=400,to_location=self.location.pk,lines=[{'item':self.serial.pk,'quantity':'2','lot':'SN-1'}])
        self.create('adjustment',expected=400,to_location=self.location.pk,lines=[{'item':self.lot_item.pk,'quantity':'1'}])
        self.create('adjustment',expected=400,to_location=self.location.pk,lines=[{'item':self.serial.pk,'quantity':'1','lot':'DUPLICATE'},{'item':self.serial.pk,'quantity':'1','lot':'DUPLICATE'}])
        self.action(self.approve(self.adjustment(quantity='1',item=self.serial,lot='SN-001')),'post')
        duplicate=self.approve(self.adjustment(quantity='1',item=self.serial,lot='SN-001'))
        self.action(duplicate,'post',400)
        transfer=self.create('transfer',from_location=self.location.pk,to_location=self.destination.pk,lines=[{'item':self.serial.pk,'quantity':'1','lot':'sn-001'}])
        self.action(self.approve(transfer),'post')
        self.assertEqual(Balance.objects.get(item=self.serial,location=self.destination).quantity,1)
        self.assertEqual(Balance.objects.filter(item=self.serial,quantity__gt=0).count(),1)

    def test_request_partial_po_commitment_and_source_validation(self):
        request=self.approve(self.create('request',lines=[{'item':self.item.pk,'quantity':'10'}]))
        first=self.create('purchase',source=request['id'],vendor=self.vendor.pk)
        self.assertEqual(Decimal(first['lines'][0]['quantity']),10)
        first=self.edit(first,lines=[{'item':self.item.pk,'source_line':request['lines'][0]['id'],'quantity':'6','unit_price':'100'}])
        second=self.create('purchase',source=request['id'],vendor=self.vendor.pk)
        self.assertEqual(Decimal(second['lines'][0]['quantity']),4)
        self.create('purchase',expected=400,source=request['id'],lines=[{'item':self.item.pk,'source_line':request['lines'][0]['id'],'quantity':'5'}])
        self.action(request,'withdraw',400)

    def test_bom_request_uses_released_snapshot_without_duplicate_demand(self):
        output=Item.objects.create(manufacturer=self.tenant,code='COOLER',name='Cooler',item_type='finished',unit='NOS',supply_route='make')
        from Commercial.models import Document as Sale,Line as SaleLine
        order=Sale.objects.create(manufacturer=self.tenant,created_by=self.admin,kind='sales_order',status='confirmed',reference='SUPPLY-SO',customer_name='Buyer',subject='Cooler')
        sale_line=SaleLine.objects.create(manufacturer=self.tenant,document=order,position=1,description='Cooler',unit='NOS',quantity=2)
        package=Package.objects.create(manufacturer=self.tenant,created_by=self.admin,kind='order',order_line=sale_line,output_item=output,output_snapshot=item_snapshot(output),reference='SUPPLY-BOM',title='Cooler',design_required=False,design_waiver='Standard',customer_approval_required=False)
        BOMLine.objects.create(manufacturer=self.tenant,package=package,position=1,item=self.item,item_snapshot=item_snapshot(self.item),quantity=5,scrap_percent=10,supply_route='buy')
        for status in ['submitted','approved','released']:package.status=status;package.save()
        request=self.create('request',package=package.pk)
        self.assertEqual(Decimal(request['lines'][0]['quantity']),11)
        self.assertEqual(Document.objects.get(pk=request['id']).source_snapshot['reference'],'SUPPLY-BOM')
        self.create('request',expected=400,package=package.pk)
        revision=Package.objects.create(manufacturer=self.tenant,created_by=self.admin,kind='order',order_line=sale_line,
            output_item=output,output_snapshot=item_snapshot(output),reference='SUPPLY-BOM-R2',title='Revised cooler',
            family=package.family,revision=2,revision_of=package,design_required=False,design_waiver='Revised standard',customer_approval_required=False)
        BOMLine.objects.create(manufacturer=self.tenant,package=revision,position=1,item=self.item,item_snapshot=item_snapshot(self.item),quantity=6,supply_route='buy')
        package.status='superseded';package.save()
        for status in ['submitted','approved','released']:revision.status=status;revision.save()
        self.create('request',expected=400,package=revision.pk)
        closed=self.action(self.approve(request),'close',reason='Old engineering requirement reconciled before replacement')
        self.assertEqual(closed['status'],'closed')
        replacement=self.create('request',package=revision.pk)
        self.assertEqual(Decimal(replacement['lines'][0]['quantity']),12)

    def test_idempotency_unknown_fields_stale_edits_and_employee_permissions(self):
        payload={'kind':'adjustment','client_request_id':str(uuid.uuid4()),'notes':'Initial stock','to_location':self.location.pk,'lines':[{'item':self.item.pk,'quantity':'2'}]}
        first=self.api.post(self.base,payload,format='json');self.assertEqual(first.status_code,201,first.data)
        duplicate=self.api.post(self.base,payload,format='json');self.assertEqual(duplicate.status_code,200)
        self.assertEqual(first.data['id'],duplicate.data['id'])
        payload['notes']='Different';self.assertEqual(self.api.post(self.base,payload,format='json').status_code,409)
        self.assertEqual(self.api.patch(self.base+str(first.data['id'])+'/',{'version':99},format='json').status_code,409)
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(self.base).status_code,200)
        self.assertEqual(self.api.post(self.base,payload,format='json').status_code,403)
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.get(self.base+str(first.data['id'])+'/').status_code,404)

    def test_bom_purchase_tracker_handoff_requires_real_receipt(self):
        from Commercial.models import Document as Sale,Line as SaleLine
        tracker=WorkOrder.objects.create(manufacturer=self.tenant,reference='SUPPLY-TRACKER',customer='Buyer',product='Cooler',
            stages=['Sales order confirmation','Bill of materials','Procurement / make planning','Goods receipt / raw inventory'],stage_index=1)
        sale=Sale.objects.create(manufacturer=self.tenant,created_by=self.admin,kind='sales_order',status='confirmed',reference='TRACKER-SO',customer_name='Buyer',subject='Cooler',tracking_order=tracker)
        sale_line=SaleLine.objects.create(manufacturer=self.tenant,document=sale,position=1,description='Cooler',unit='NOS',quantity=1)
        output=Item.objects.create(manufacturer=self.tenant,code='TRACKER-COOLER',name='Cooler',item_type='finished',unit='NOS',supply_route='make')
        package=Package.objects.create(manufacturer=self.tenant,created_by=self.admin,kind='order',order_line=sale_line,output_item=output,reference='TRACKER-BOM',title='Cooler',design_required=False,design_waiver='Standard',customer_approval_required=False)
        BOMLine.objects.create(manufacturer=self.tenant,package=package,position=1,item=self.item,item_snapshot=item_snapshot(self.item),quantity=5,supply_route='buy')
        for status in ['submitted','approved','released']:package.status=status;package.save()
        request=self.approve(self.create('request',package=package.pk))
        tracker.refresh_from_db();self.assertEqual(tracker.stage_index,2)
        po=self.create('purchase',source=request['id'],vendor=self.vendor.pk,payment_terms='30 days',delivery_terms='Delivered')
        po=self.edit(po,lines=[{'item':self.item.pk,'source_line':request['lines'][0]['id'],'quantity':'5','unit_price':'100'}])
        po=self.action(self.approve(po),'issue')
        tracker.refresh_from_db();self.assertEqual(tracker.stage_index,2);self.assertEqual(Balance.objects.count(),0)
        self.posted_receipt(po,quantity='5',accepted='5')
        tracker.refresh_from_db();self.assertEqual(tracker.stage_index,3)

    def test_location_deactivation_requires_empty_stock_and_pagination(self):
        self.action(self.approve(self.adjustment()),'post')
        response=self.api.patch('/api/Supply/supply-test/locations/'+str(self.location.pk)+'/',{'version':0,'active':False,'reason':'Closing'},format='json')
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.api.get('/api/Supply/supply-test/balances/?page_size=100').status_code,400)
        self.assertEqual(self.api.get('/api/Supply/supply-test/movements/').data['count'],1)
        self.assertEqual(self.api.get('/api/Supply/supply-test/balances/?search=RAW').data['count'],1)
        self.assertEqual(self.api.get('/api/Supply/supply-test/movements/?search=Steel%20sheet').data['count'],1)

    def test_failed_multi_line_post_rolls_back_all_balances_and_events(self):
        self.action(self.approve(self.adjustment()),'post')
        doc=self.create('adjustment',to_location=self.location.pk,adjustment_direction='decrease',lines=[
            {'item':self.item.pk,'quantity':'2'}, {'item':self.item.pk,'quantity':'20'}])
        approved=self.approve(doc)
        before=Movement.objects.count()
        self.action(approved,'post',400)
        self.assertEqual(Balance.objects.get().quantity,10)
        self.assertEqual(Movement.objects.count(),before)
        self.assertEqual(Document.objects.get(pk=doc['id']).status,'approved')

    def test_manual_po_close_frees_unfulfilled_request_for_another_vendor_order(self):
        request=self.approve(self.create('request',lines=[{'item':self.item.pk,'quantity':'10'}]))
        po=self.create('purchase',source=request['id'],vendor=self.vendor.pk,payment_terms='30 days',delivery_terms='Delivered')
        po=self.edit(po,lines=[{'item':self.item.pk,'source_line':request['lines'][0]['id'],'quantity':'10','unit_price':'100'}])
        po=self.action(self.approve(po),'issue')
        self.posted_receipt(po,quantity='6',accepted='6')
        current=self.api.get(self.base+str(po['id'])+'/').data
        closed=self.action(current,'close',reason='Supplier cannot supply remaining four units')
        self.assertEqual(closed['status'],'closed')
        replacement=self.create('purchase',source=request['id'],vendor=self.vendor.pk)
        self.assertEqual(Decimal(replacement['lines'][0]['quantity']),4)
        request=self.api.get(self.base+str(request['id'])+'/').data
        self.action(request,'close',400)
        self.action(replacement,'cancel')
        closed_request=self.action(request,'close',reason='Engineering demand is replaced; no further purchases')
        self.assertEqual(closed_request['status'],'closed')
        self.create('purchase',expected=400,source=request['id'],vendor=self.vendor.pk)

    def test_service_receipt_is_acceptance_without_physical_stock(self):
        service=Item.objects.create(manufacturer=self.tenant,code='FREIGHT',name='Freight service',item_type='service',unit='HOUR',supply_route='buy')
        po=self.purchase(quantity='2',item=service)
        receipt=self.create('receipt',source=po['id'],external_reference='SERVICE-ACCEPTANCE',lines=[
            {'item':service.pk,'source_line':po['lines'][0]['id'],'quantity':'2','accepted_quantity':'2','notes':'Service completed'}])
        self.action(self.approve(receipt),'post')
        self.assertEqual(Balance.objects.count(),0)
        self.assertEqual(Movement.objects.count(),0)
        self.assertEqual(Document.objects.get(pk=po['id']).status,'closed')

    def test_raw_rls_stock_guard_append_only_and_foreign_keys(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL required')
        posted=self.action(self.approve(self.adjustment()),'post')
        with connection.cursor() as cursor:
            cursor.execute('CREATE ROLE supply_test_runtime NOLOGIN')
            cursor.execute('GRANT USAGE ON SCHEMA public TO supply_test_runtime')
            cursor.execute('GRANT SELECT ON core_manufacturer,core_membership,auth_user,core_manufacturerrole,core_manufacturerentitlement,"ManufacturingMasters_item","ManufacturingMasters_party","ManufacturingEngineering_package" TO supply_test_runtime')
            for table in ['document','line','location','balance','movement','event','attachment','numbersequence']:
                cursor.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON "ManufacturingSupply_{table}" TO supply_test_runtime')
            cursor.execute('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO supply_test_runtime')
            cursor.execute('SET LOCAL ROLE supply_test_runtime')
        set_context(None,None);self.assertEqual(Balance.objects.count(),0)
        set_context(self.admin.pk,self.tenant.pk)
        self.assertEqual(Balance.objects.count(),1)
        self.assertEqual(Balance.objects.update(quantity=999),0)
        self.assertEqual(Movement.objects.update(reason='Tampered'),0)
        self.assertEqual(Event.objects.update(reason='Tampered'),0)
        self.assertEqual(Line.objects.update(quantity=999),0)
        with self.assertRaises(DatabaseError),transaction.atomic():Document.objects.filter(pk=posted['id']).update(status='draft')
        set_context(self.other.pk,self.other_tenant.pk);self.assertEqual(Balance.objects.count(),0)
        with self.assertRaises(DatabaseError),transaction.atomic():
            Document.objects.create(manufacturer=self.other_tenant,created_by=self.other,kind='purchase',reference='CROSS',vendor=self.vendor)
            with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        with connection.cursor() as cursor:cursor.execute('RESET ROLE')
