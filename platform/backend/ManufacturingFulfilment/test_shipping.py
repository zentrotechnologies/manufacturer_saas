import io,tempfile,uuid
from datetime import timedelta
from decimal import Decimal
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection,transaction,DatabaseError
from django.test import TestCase,override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from core.tenancy import set_context
from ManufacturingSupply.models import Balance,Movement
from . import tests as packing_tests
from .models import Shipment,Pack,PackLine,ShipmentEvent,TransitEvent,DeliveryReceipt,DeliveryLine,ReturnReceipt,TransitLoss
from . import shipping_services as services


class ShippingTests(TestCase):
    @classmethod
    def setUpTestData(cls):packing_tests.PackingTests.setUpTestData.__func__(cls)

    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        override=override_settings(MEDIA_ROOT=temp.name);override.enable();self.addCleanup(override.disable)
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.base='/api/Fulfilment/packing-test/shipments/'

    def post(self,url,body,expected=200):
        result=self.api.post(url,body,format='json');self.assertEqual(result.status_code,expected,result.data);return result.data

    def package(self,quantity='2'):
        base='/api/Fulfilment/packing-test/packs/'
        pack=self.post(base,packing_tests.PackingTests.payload(self,quantity),201)
        for action in ['submit','approve_pack']:
            pack=self.post(base+str(pack['id'])+'/actions/',{'version':pack['version'],'action':action,'reason':'Checked finished goods package','checks':{key:True for key in ['contents_checked','protection_checked','labels_checked','measurements_checked']}})
        return pack

    def payload(self,packages,**changes):
        values={'order':self.order.pk,'packages':[p['id'] for p in packages],'planned_dispatch':str(timezone.localdate()),'expected_delivery':str(timezone.localdate()+timedelta(days=3)),
            'transport_mode':'road','carrier_name':'Pilot carrier','vehicle_number':'MH01 QA 1234','driver_name':'QA driver','driver_phone':'+91 9000000001',
            'tracking_reference':'LR-PILOT-001','document_reference':'DC-PILOT-001','delivery_contact':'Buyer receiving team','delivery_phone':'+91 9000000002',
            'destination_address':'Pilot delivery address','instructions':'Keep upright and protect cooler casing.'}
        values.update(changes);return values

    def create(self,packages=None,expected=201,**changes):return self.post(self.base,self.payload(packages or [self.package()],**changes),expected)

    def action(self,shipment,action,expected=200,**changes):
        values={'version':shipment['version'],'action':action,'reason':'Shipment plan and handover verified','checks':{k:True for k in ['packages_checked','documents_checked','transport_checked']}}
        values.update(changes);return self.post(self.base+str(shipment['id'])+'/actions/',values,expected)

    def dispatched(self,shipment=None):
        shipment=shipment or self.create()
        for action in ['submit','approve','dispatch']:shipment=self.action(shipment,action)
        return shipment

    def evidence(self,shipment,kind):
        image=Image.new('RGB',(30,30),'white');buffer=io.BytesIO();image.save(buffer,'PNG')
        response=self.api.post(self.base+str(shipment['id'])+'/attachments/',{'kind':kind,'file':SimpleUploadedFile('proof.png',buffer.getvalue(),content_type='image/png')},format='multipart')
        self.assertEqual(response.status_code,201,response.data);return response.data,response.data['attachments'][-1]['id']

    def deliver(self,shipment,accepted='2',damaged='0',refused='0',expected=201,**changes):
        shipment,proof=self.evidence(shipment,'delivery_evidence')
        values={'version':shipment['version'],'occurred_at':timezone.now().isoformat(),'recipient_name':'Buyer receiving operator','receipt_reference':'POD-PILOT-001','notes':'Inspected receiving quantities recorded at delivery.',
            'proof':proof,'lines':[{'pack_line':shipment['lines'][0]['id'],'accepted_quantity':accepted,'damaged_quantity':damaged,'refused_quantity':refused,'notes':'Damage or refusal documented against the physical delivery.'}]}
        values.update(changes);return self.post(self.base+str(shipment['id'])+'/deliveries/',values,expected)

    def receive_return(self,shipment,source,accepted='1',scrap='0',expected=201,**changes):
        shipment,proof=self.evidence(shipment,'return_inspection')
        values={'version':shipment['version'],'delivery_line':source,'received_at':timezone.now().isoformat(),'accepted_quantity':accepted,'scrap_quantity':scrap,'location':self.store.pk,
            'inspection_notes':'Returned product received and inspected against the approved engineering specification.','proof':proof}
        values.update(changes);return self.post(self.base+str(shipment['id'])+'/returns/',values,expected)

    def force_constraints(self):
        if connection.vendor=='postgresql':
            with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE');cursor.execute('SET CONSTRAINTS ALL DEFERRED')

    def test_dispatch_releases_holds_posts_once_and_freezes_packages(self):
        shipment=self.dispatched();stock=Balance.objects.get(pk=self.balance.pk)
        self.assertEqual(stock.quantity,2);self.assertEqual(stock.reserved,0)
        self.assertEqual(Pack.objects.get(pk=shipment['packages'][0]['id']).status,'dispatched')
        self.assertEqual(PackLine.objects.get().held_quantity,0)
        self.action({**shipment,'version':0},'dispatch')
        self.assertEqual(Movement.objects.filter(source_kind='dispatch').count(),1)
        self.action(shipment,'cancel',400)
        self.force_constraints()

    def test_complete_delivery_with_proof_then_close(self):
        shipment=self.deliver(self.dispatched());self.assertEqual(shipment['status'],'delivered');self.assertEqual(shipment['lines'][0]['accepted'],'2.000')
        shipment=self.action(shipment,'close');self.assertEqual(shipment['status'],'closed')
        self.assertEqual(Movement.objects.filter(source_kind='dispatch').count(),1)
        self.force_constraints()

    def test_partial_delivery_and_failed_attempt_allow_remaining_redelivery(self):
        shipment=self.deliver(self.dispatched(),'1');self.assertEqual(shipment['status'],'in_transit');self.assertEqual(shipment['lines'][0]['outstanding'],'1.000')
        shipment=self.post(self.base+str(shipment['id'])+'/transit/',{'version':shipment['version'],'kind':'failed_attempt','occurred_at':timezone.now().isoformat(),'location':'Buyer gate','notes':'Receiving team unavailable for remaining unit.'},201)
        self.assertEqual(shipment['status'],'exception')
        shipment=self.deliver(shipment,'1');self.assertEqual(shipment['status'],'delivered');self.force_constraints()

    def test_refused_return_reopens_order_and_reusable_batch_capacity(self):
        shipment=self.deliver(self.dispatched(),'1',refused='1');self.assertEqual(shipment['status'],'exception')
        sources=self.api.get(self.base+str(shipment['id'])+'/return-sources/').data
        self.assertEqual(sources['count'],1);self.assertEqual(Decimal(sources['results'][0]['remaining']),1)
        self.action(shipment,'close',400)
        source=shipment['changed_delivery']['lines'][0]['id']
        shipment=self.receive_return(shipment,source)
        self.assertEqual(Balance.objects.get(pk=self.balance.pk).quantity,3)
        self.assertEqual(PackLine.objects.get().order_reopened_quantity,1);self.assertEqual(PackLine.objects.get().output_reusable_quantity,1)
        self.package('3');self.action(shipment,'close');self.force_constraints()

    def test_return_scrap_does_not_add_stock_or_reusable_output(self):
        shipment=self.deliver(self.dispatched(),'1',damaged='1');source=shipment['changed_delivery']['lines'][0]['id']
        self.receive_return(shipment,source,accepted='0',scrap='1')
        self.assertEqual(Balance.objects.get(pk=self.balance.pk).quantity,2);self.assertEqual(PackLine.objects.get().output_reusable_quantity,0)
        self.assertEqual(Movement.objects.filter(source_kind='customer_return').count(),0)
        response=self.api.post('/api/Fulfilment/packing-test/packs/',packing_tests.PackingTests.payload(self,'3'),format='json');self.assertEqual(response.status_code,400,response.data)
        self.force_constraints()

    def test_return_and_delivery_cannot_exceed_remaining_quantities(self):
        shipment=self.dispatched();self.deliver(shipment,'3',expected=400)
        shipment=self.deliver(shipment,'1',refused='1');source=shipment['changed_delivery']['lines'][0]['id']
        self.receive_return(shipment,source,accepted='2',expected=400)
        shipment=self.api.get(self.base+str(shipment['id'])+'/').data
        self.receive_return(shipment,source);self.assertEqual(ReturnReceipt.objects.count(),1)
        shipment=self.api.get(self.base+str(shipment['id'])+'/').data;self.receive_return(shipment,source,expected=400)

    def test_loss_requires_evidence_and_confirmation_and_no_second_stock_decrement(self):
        shipment=self.dispatched();shipment,proof=self.evidence(shipment,'carrier_claim')
        values={'version':shipment['version'],'pack_line':shipment['lines'][0]['id'],'quantity':'1','reason':'Carrier confirmed one cooler lost during transit; investigation documented.','claim_reference':'CLAIM-001','proof':proof,'loss_confirmed':False}
        self.post(self.base+str(shipment['id'])+'/losses/',values,400)
        values['loss_confirmed']=True;shipment=self.post(self.base+str(shipment['id'])+'/losses/',values,201)
        shipment=self.deliver(shipment,'1');self.action(shipment,'close');self.assertEqual(Balance.objects.get(pk=self.balance.pk).quantity,2)
        self.assertEqual(PackLine.objects.get().order_reopened_quantity,1);self.assertEqual(PackLine.objects.get().output_reusable_quantity,0);self.force_constraints()

    def test_cancellation_unassigns_packages_without_unpacking(self):
        package=self.package();shipment=self.create([package]);shipment=self.action(self.action(shipment,'submit'),'approve')
        self.action(shipment,'cancel');package=Pack.objects.get(pk=package['id'])
        self.assertIsNone(package.shipment_id);self.assertEqual(package.status,'packed');self.assertEqual(Balance.objects.get(pk=self.balance.pk).reserved,2)
        self.create([{'id':package.pk}])

    def test_packages_exclusive_and_assigned_package_cannot_be_unpacked(self):
        package=self.package();shipment=self.create([package]);self.create([package],expected=400)
        response=self.api.post('/api/Fulfilment/packing-test/packs/'+str(package['id'])+'/actions/',{'version':Pack.objects.get(pk=package['id']).version,'action':'unpack','reason':'Cannot unpack assigned shipment'},format='json');self.assertEqual(response.status_code,400)
        shipment=self.api.get(self.base+str(shipment['id'])+'/').data
        result=self.api.patch(self.base+str(shipment['id'])+'/',{'version':shipment['version'],'carrier_name':'Updated carrier'},format='json');self.assertEqual(result.status_code,200,result.data)

    def test_dates_transport_choices_and_required_dispatch_checks(self):
        package=self.package();self.create([package],expected=400,transport_mode='invalid')
        self.create([package],expected=400,destination_address='Different destination without an explanation')
        self.create([package],expected=400,delivery_phone='-------')
        self.create([package],expected=400,expected_delivery=str(timezone.localdate()-timedelta(days=1)))
        shipment=self.create([package],tracking_reference='');shipment=self.action(self.action(shipment,'submit'),'approve');self.action(shipment,'dispatch',400)
        self.action(shipment,'dispatch',400,checks={})

    def test_proof_required_and_wrong_evidence_kind_rejected(self):
        shipment=self.dispatched();shipment,proof=self.evidence(shipment,'transport_document')
        values={'version':shipment['version'],'occurred_at':timezone.now().isoformat(),'recipient_name':'Buyer','receipt_reference':'POD','notes':'Delivery evidence type must match the action.','proof':proof,'lines':[{'pack_line':shipment['lines'][0]['id'],'accepted_quantity':'2'}]}
        self.post(self.base+str(shipment['id'])+'/deliveries/',values,400)
        values.pop('proof');self.post(self.base+str(shipment['id'])+'/deliveries/',values,400)

    def test_future_transit_stale_versions_and_frozen_plan(self):
        shipment=self.dispatched();self.post(self.base+str(shipment['id'])+'/transit/',{'version':shipment['version'],'kind':'delayed','occurred_at':(timezone.now()+timedelta(days=1)).isoformat(),'location':'Road','notes':'Future delivery status is not actual evidence.'},400)
        result=self.api.patch(self.base+str(shipment['id'])+'/',{'version':shipment['version'],'carrier_name':'Tamper'},format='json');self.assertEqual(result.status_code,400)
        self.action({**shipment,'version':0},'close',409)

    def test_retry_identifiers_replay_delivery_without_duplicate_facts(self):
        shipment=self.dispatched();shipment,proof=self.evidence(shipment,'delivery_evidence');key=str(uuid.uuid4())
        values={'version':shipment['version'],'client_request_id':key,'occurred_at':timezone.now().isoformat(),'recipient_name':'Buyer','receipt_reference':'POD-RETRY','notes':'Two units accepted with evidence and retry protection.','proof':proof,'lines':[{'pack_line':shipment['lines'][0]['id'],'accepted_quantity':'2'}]}
        self.post(self.base+str(shipment['id'])+'/deliveries/',values,201);values['version']=0;self.post(self.base+str(shipment['id'])+'/deliveries/',values)
        self.assertEqual(DeliveryReceipt.objects.count(),1)
        values['notes']='Changed retry content must be rejected.';self.post(self.base+str(shipment['id'])+'/deliveries/',values,400);self.force_constraints()

    def test_employee_read_only_and_other_tenant_denied(self):
        shipment=self.create();self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(self.base).data['count'],1);self.action(shipment,'submit',403)
        self.api.force_authenticate(self.other);self.assertEqual(self.api.get(self.base+str(shipment['id'])+'/').status_code,404)

    def order_output(self):
        from ManufacturingProduction import tests as production_tests
        from ManufacturingEngineering.models import Package
        from ManufacturingProduction.models import OutputReport
        runner=production_tests.ProductionTests(methodName='runTest')
        runner.admin=self.admin;runner.tenant=self.tenant;runner.raw=self.raw;runner.raw_store=self.store;runner.fg_store=self.store
        runner.package=Package.objects.get(manufacturer=self.tenant,kind='order');runner.api=self.api;runner.base='/api/Production/packing-test/jobs/'
        from ManufacturingSupply import services as stock
        stock.move_stock(self.tenant,self.admin,self.raw,self.store,'',Decimal('4'),'opening_test','ORDER-REPLACEMENT-RAW','Replacement integration fixture raw stock')
        job=runner.inspect_post(runner.output_report(runner.operation(runner.prepared())))
        runner.action(job,'complete');self.report=OutputReport.objects.get(pk=job['changed_output']['id'])
        return runner

    def test_order_production_capacity_reopens_only_for_lost_output(self):
        runner=self.order_output();ship=self.dispatched();ship,proof=self.evidence(ship,'carrier_claim')
        ship=self.post(self.base+str(ship['id'])+'/losses/',{'version':ship['version'],'pack_line':ship['lines'][0]['id'],'quantity':'1','reason':'Confirmed lost order output requires one controlled replacement.','claim_reference':'REPLACE-LOSS','proof':proof,'loss_confirmed':True},201)
        planning=self.api.get('/api/Production/packing-test/planning/',{'package':runner.package.pk}).data
        self.assertEqual(planning['results'][0]['available_to_plan'],'3.000')
        runner.create(quantity='3');runner.create(quantity='1',expected=400)

    def test_good_return_does_not_authorize_duplicate_manufacturing(self):
        runner=self.order_output();ship=self.deliver(self.dispatched(),'1',refused='1')
        self.receive_return(ship,ship['changed_delivery']['lines'][0]['id'])
        runner.create(quantity='3',expected=400);runner.create(quantity='2')

    def test_raw_sql_tenant_isolation_frozen_history_and_reconciliation(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL required')
        shipment=self.deliver(self.dispatched(),'1');self.force_constraints()
        with connection.cursor() as cursor:
            cursor.execute('CREATE ROLE shipping_test_runtime NOLOGIN')
            cursor.execute('GRANT USAGE ON SCHEMA public TO shipping_test_runtime')
            cursor.execute('GRANT SELECT ON ALL TABLES IN SCHEMA public TO shipping_test_runtime')
            for name in ['shipment','pack','packline','shipmentevent','transitevent','deliveryreceipt','deliveryline','returnreceipt','transitloss','shipmentattachment']:
                cursor.execute(f'GRANT INSERT,UPDATE,DELETE ON "ManufacturingFulfilment_{name}" TO shipping_test_runtime')
            cursor.execute('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO shipping_test_runtime');cursor.execute('SET LOCAL ROLE shipping_test_runtime')
        set_context(None,None);self.assertEqual(Shipment.objects.count(),0)
        set_context(self.admin.pk,self.tenant.pk);self.assertEqual(Shipment.objects.count(),1)
        self.assertEqual(ShipmentEvent.objects.update(reason='Tamper'),0);self.assertEqual(DeliveryReceipt.objects.update(notes='Tamper'),0)
        with self.assertRaises(DatabaseError),transaction.atomic():Shipment.objects.filter(pk=shipment['id']).update(vehicle_number='Tamper')
        with self.assertRaises(DatabaseError),transaction.atomic():PackLine.objects.update(order_reopened_quantity=1)
        receipt=DeliveryReceipt.objects.get()
        with self.assertRaisesMessage(DatabaseError,'exceed dispatched goods'),transaction.atomic():
            extra=DeliveryReceipt.objects.create(manufacturer=self.tenant,shipment_id=shipment['id'],occurred_at=timezone.now(),recipient_name='Tampered receipt',receipt_reference='EXCESS',notes='Raw excess receipt',proof=receipt.proof,actor=self.admin)
            DeliveryLine.objects.create(manufacturer=self.tenant,receipt=extra,pack_line_id=shipment['lines'][0]['id'],accepted_quantity=10)
            self.force_constraints()
        set_context(self.other.pk,self.other_tenant.pk);self.assertEqual(Shipment.objects.count(),0)
        with connection.cursor() as cursor:cursor.execute('RESET ROLE')
