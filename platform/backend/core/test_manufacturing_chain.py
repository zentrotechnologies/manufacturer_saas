"""Cross-module acceptance: one real API document lineage, no posted-state fixtures."""
import io
import json
from pathlib import Path
from psycopg2 import sql
from datetime import timedelta
from decimal import Decimal

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from Commercial import tests as commercial
from ManufacturingMasters.models import Item, Party
from ManufacturingSupply.models import Location, Balance, Movement
from core.models import Workflow, WorkOrder
from core.jwt import issue_token


class ManufacturingChainTests(TestCase):
    payload = commercial.CommercialWorkflowTests.payload
    create = commercial.CommercialWorkflowTests.create
    action = commercial.CommercialWorkflowTests.action
    edit = commercial.CommercialWorkflowTests.edit
    quote = commercial.CommercialWorkflowTests.quote

    @classmethod
    def setUpTestData(cls):
        commercial.CommercialWorkflowTests.setUpTestData.__func__(cls)
        cls.raw = Item.objects.create(manufacturer=cls.tenant, code='CHAIN-STEEL', name='Steel', item_type='raw', unit='KG', supply_route='buy')
        cls.output = Item.objects.create(manufacturer=cls.tenant, code='CHAIN-CRANE', name='Crane', item_type='finished', unit='NOS', supply_route='make')
        cls.vendor = Party.objects.create(manufacturer=cls.tenant, code='CHAIN-VENDOR', name='Supplier', kind='vendor', email='supplier@example.com', billing_address='Supplier address')
        cls.store = Location.objects.create(manufacturer=cls.tenant, code='CHAIN-STORE', name='Factory store')
        Workflow.objects.filter(manufacturer=cls.tenant).update(stages=['Enquiry','Quotation','Sales order','Sales order confirmation','Designing / GA drawings','BOM','Procurement','Raw inventory increment','Production','Packaging','Logistics','Delivery'])
        if connection.vendor == 'postgresql':
            # Reproduce inspected live privileges in this disposable test database.
            grants = json.loads(Path(__file__).with_name('runtime_test_grants.json').read_text(encoding='utf-8'))
            with connection.cursor() as cursor:
                for table, privilege in grants['tables']:
                    assert privilege in {'SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'}
                    cursor.execute(sql.SQL('GRANT {} ON TABLE {} TO zentro_manufacturer_app').format(sql.SQL(privilege), sql.Identifier(table)))
                for table, column, privilege in grants['columns']:
                    assert privilege in {'SELECT','INSERT','UPDATE','REFERENCES'}
                    cursor.execute(sql.SQL('GRANT {} ({}) ON TABLE {} TO zentro_manufacturer_app').format(sql.SQL(privilege),sql.Identifier(column),sql.Identifier(table)))
                for sequence, privilege in grants['sequences']:
                    assert privilege in {'SELECT','UPDATE','USAGE'}
                    cursor.execute(sql.SQL('GRANT {} ON SEQUENCE {} TO zentro_manufacturer_app').format(sql.SQL(privilege),sql.Identifier(sequence)))

    def setUp(self):
        commercial.CommercialWorkflowTests.setUp(self)
        self.api.force_authenticate(user=None)
        self.api.credentials(HTTP_AUTHORIZATION='Bearer ' + issue_token(self.admin))

    def post(self, url, values, expected=200, multipart=False):
        result = self.api.post(url, values, format='multipart' if multipart else 'json')
        self.assertEqual(result.status_code, expected, result.data)
        return result.data

    def transition(self, url, document, action, **extra):
        return self.post(url + 'actions/', {'version':document['version'], 'action':action, 'reason':'Cross-module acceptance evidence', **extra})

    def image(self):
        buffer = io.BytesIO(); Image.new('RGB', (50,50), 'white').save(buffer, 'PNG')
        return SimpleUploadedFile('acceptance.png', buffer.getvalue(), content_type='image/png')

    def test_enquiry_through_delivered_order_with_restricted_role(self):
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
                cursor.execute('SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user')
                self.assertEqual(cursor.fetchone(), (False, False))
        try:
            self.run_chain()
        finally:
            if connection.vendor == 'postgresql':
                with connection.cursor() as cursor: cursor.execute('RESET ROLE')

    def run_chain(self):
        day = timezone.localdate()
        quote = self.quote(issued=True)
        order = self.action(self.action(quote, 'accept'), 'convert')
        order = self.edit(order, customer_po='CHAIN-PO', customer_po_date=str(day), delivery_date=str(day+timedelta(days=20)))
        order = self.action(self.action(self.action(order, 'submit'), 'approve'), 'confirm')
        self.assertEqual(order['status'], 'confirmed')
        line = order['items'][0]['id']
        engineering = '/api/Engineering/commercial-test/packages/'
        package = self.post(engineering, {'kind':'order','order_line':line,'output_item':self.output.pk,'title':'Crane order engineering','output_quantity':'1','design_required':True,'customer_approval_required':True,'lines':[{'item':self.raw.pk,'quantity':'2','scrap_percent':'0','supply_route':'buy'}]}, 201)
        package_url = engineering + str(package['id']) + '/'
        for kind, number in [('drawing','CHAIN-GA'), ('evidence','CHAIN-CUSTOMER')]:
            if kind == 'evidence':
                for action in ['submit','approve']: package = self.transition(package_url, package, action)
            package = self.post(package_url+'drawings/', {'version':package['version'],'kind':kind,'drawing_number':number,'drawing_revision':'A','title':'General arrangement / customer approval','file':self.image()}, 201, True)
        for action in ['customer_approve','release']: package = self.transition(package_url, package, action)
        supply = '/api/Supply/commercial-test/documents/'
        request = self.post(supply, {'kind':'request','package':package['id'],'expected_date':str(day+timedelta(days=7)),'notes':'Released engineering purchase demand'}, 201)
        for action in ['submit','approve']: request = self.transition(supply+str(request['id'])+'/', request, action)
        self.assertEqual(request['lines'][0]['quantity'], '4.000')
        po = self.post(supply, {'kind':'purchase','source':request['id'],'vendor':self.vendor.pk,'expected_date':str(day+timedelta(days=7)),'payment_terms':'30 days','delivery_terms':'Factory store','notes':'Buy released engineering material','lines':[{'item':self.raw.pk,'source_line':request['lines'][0]['id'],'quantity':'4','unit_price':'100','tax_percent':'18'}]}, 201)
        for action in ['submit','approve','issue']: po = self.transition(supply+str(po['id'])+'/', po, action)
        self.assertEqual(Movement.objects.count(), 0)
        receipt = self.post(supply, {'kind':'receipt','source':po['id'],'to_location':self.store.pk,'external_reference':'CHAIN-DN','lines':[{'item':self.raw.pk,'source_line':po['lines'][0]['id'],'quantity':'4','accepted_quantity':'4','notes':'Inspected steel'}]}, 201)
        for action in ['submit','approve','post']: receipt = self.transition(supply+str(receipt['id'])+'/', receipt, action)
        raw = Balance.objects.get(item=self.raw)
        self.assertEqual(raw.quantity, Decimal('4'))
        production = '/api/Production/commercial-test/jobs/'
        job = self.post(production, {'package':package['id'],'title':'Crane order production','quantity':'2','planned_start':str(day),'due_date':str(day+timedelta(days=10)),'output_location':self.store.pk,'instructions':'Build against released customer-approved GA/BOM'}, 201)
        job_url = production+str(job['id'])+'/'
        for action in ['submit','approve','release']: job = self.transition(job_url, job, action)
        material_url = job_url+f"materials/{job['materials'][0]['id']}/"
        job = self.transition(material_url, job, 'reserve', balance=raw.pk, quantity='4')
        reservation = self.api.get(material_url+'reservations/').data['results'][0]
        job = self.transition(material_url, job, 'issue', reservation=reservation['id'], quantity='4')
        issue = self.api.get(job_url+'material-entries/?kind=issue').data['results'][0]
        job = self.transition(job_url, job, 'start')
        job = self.transition(material_url, job, 'consume', source_issue=issue['id'], quantity='4')
        job = self.post(job_url+f"operations/{job['operations'][0]['id']}/entries/", {'version':job['version'],'quantity':'2','good_quantity':'2','minutes':'60','operator_name':'Acceptance operator'})
        job = self.post(job_url+'outputs/', {'version':job['version'],'quantity':'2','location':self.store.pk}, 201)
        output = job['changed_output']['id']
        output_url = job_url+f'outputs/{output}/'
        job = self.post(output_url+'actions/', {'version':job['version'],'action':'inspect','accepted_quantity':'2','scrap_quantity':'0','rework_quantity':'0','inspection_notes':'Both finished cranes inspected'})
        job = self.transition(output_url, job, 'post')
        job = self.transition(job_url, job, 'complete')
        finished = Balance.objects.get(item=self.output)
        self.assertEqual(finished.quantity, Decimal('2'))
        packs = '/api/Fulfilment/commercial-test/packs/'
        pack = self.post(packs, {'order':order['id'],'package_type':'crate','net_weight':'50','gross_weight':'55','length_cm':'120','width_cm':'80','height_cm':'100','marks':'CHAIN CASE','seal_number':'CHAIN-SEAL','handling_instructions':'Lift at marked points','lines':[{'order_line':line,'output':output,'balance':finished.pk,'quantity':'2'}]}, 201)
        for action in ['submit','approve_pack']: pack = self.transition(packs+str(pack['id'])+'/', pack, action, checks={k:True for k in ['contents_checked','protection_checked','labels_checked','measurements_checked']})
        shipments = '/api/Fulfilment/commercial-test/shipments/'
        shipment = self.post(shipments, {'order':order['id'],'packages':[pack['id']],'planned_dispatch':str(day),'expected_delivery':str(day+timedelta(days=3)),'transport_mode':'road','carrier_name':'Acceptance carrier','vehicle_number':'MH01 QA 1234','driver_name':'QA driver','driver_phone':'+91 9000000001','tracking_reference':'CHAIN-LR','document_reference':'CHAIN-DC','delivery_contact':'Buyer','delivery_phone':'+91 9000000002','destination_address':order['shipping_address'],'instructions':'Protect crane assembly'}, 201)
        shipment_url = shipments+str(shipment['id'])+'/'
        for action in ['submit','approve','dispatch']: shipment = self.transition(shipment_url, shipment, action, checks={k:True for k in ['packages_checked','documents_checked','transport_checked']})
        proof = self.post(shipment_url+'attachments/', {'kind':'delivery_evidence','file':self.image()}, 201, True)
        shipment = self.post(shipment_url+'deliveries/', {'version':proof['version'],'occurred_at':timezone.now().isoformat(),'recipient_name':'Buyer receiving operator','receipt_reference':'CHAIN-POD','notes':'Both units physically received','proof':proof['attachments'][-1]['id'],'lines':[{'pack_line':shipment['lines'][0]['id'],'accepted_quantity':'2','damaged_quantity':'0','refused_quantity':'0','notes':'Received intact'}]}, 201)
        self.assertEqual(shipment['status'], 'delivered')
        shipment = self.transition(shipment_url, shipment, 'close')
        self.assertEqual(shipment['status'], 'closed')
        raw.refresh_from_db(); finished.refresh_from_db()
        self.assertEqual((raw.quantity, finished.quantity, finished.reserved), (Decimal('0'),Decimal('0'),Decimal('0')))
        report = self.api.get('/api/Reports/commercial-test/shipping/').data['results'][0]
        self.assertEqual(report['accepted'], '2.000')
        self.assertEqual(report['in_transit'], '0.000')
        self.assertEqual(Movement.objects.filter(source_kind='dispatch').count(), 1)
        tracker = WorkOrder.objects.get(pk=order['tracking_order_id'])
        self.assertEqual(tracker.stages[tracker.stage_index], 'Delivery')
