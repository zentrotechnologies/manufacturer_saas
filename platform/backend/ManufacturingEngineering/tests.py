from core.testing import licensed_manufacturer
import io
import tempfile
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection,transaction,DatabaseError
from django.test import TestCase,override_settings
from rest_framework.test import APIClient
from PIL import Image
from core.models import Manufacturer,Membership,Workflow,WorkOrder
from core.tenancy import set_context
from Commercial.models import Document,Line as SalesLine
from ManufacturingMasters.models import Item
from .models import Package,BOMLine,Event,Drawing
from . import services


class EngineeringTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.admin=User.objects.create_user(username='engineering-admin')
        cls.employee=User.objects.create_user(username='engineering-employee')
        cls.other=User.objects.create_user(username='engineering-other')
        cls.tenant=licensed_manufacturer(name='Factory',slug='engineering-test',industry='Engineering')
        cls.other_tenant=licensed_manufacturer(name='Other',slug='engineering-other',industry='Engineering')
        Membership.objects.create(user=cls.admin,manufacturer=cls.tenant,role='admin')
        Membership.objects.create(user=cls.employee,manufacturer=cls.tenant,role='employee')
        Membership.objects.create(user=cls.other,manufacturer=cls.other_tenant,role='admin')
        cls.raw=Item.objects.create(manufacturer=cls.tenant,code='STEEL',name='Steel',item_type='raw',unit='KG',supply_route='buy')
        cls.output=Item.objects.create(manufacturer=cls.tenant,code='CRANE',name='Crane',item_type='finished',unit='NOS',supply_route='make')
        cls.sub=Item.objects.create(manufacturer=cls.tenant,code='FRAME',name='Frame',item_type='subassembly',unit='NOS',supply_route='make')
        cls.order=Document.objects.create(manufacturer=cls.tenant,created_by=cls.admin,kind='sales_order',status='confirmed',reference='SO-ENG-TEST',customer_name='Buyer',subject='Crane')
        cls.order_line=SalesLine.objects.create(manufacturer=cls.tenant,document=cls.order,position=1,description='Crane',unit='NOS',quantity=2)

    def setUp(self):
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        override=override_settings(MEDIA_ROOT=directory.name);override.enable();self.addCleanup(override.disable)
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.base='/api/Engineering/engineering-test/packages/'

    def payload(self,**changes):
        values={'kind':'order','order_line':self.order_line.pk,'output_item':self.output.pk,'title':'10 tonne EOT crane',
            'output_quantity':'1.000','design_required':True,'customer_approval_required':True,
            'lines':[{'item':self.raw.pk,'quantity':'100.000','scrap_percent':'5.00','supply_route':'buy'}]}
        values.update(changes);return values

    def create(self,**changes):
        response=self.api.post(self.base,self.payload(**changes),format='json');self.assertEqual(response.status_code,201,response.data);return response.data

    def action(self,package,action,expected=200,reason='QA technical review / customer reference'):
        response=self.api.post(self.base+str(package['id'])+'/actions/',{'version':package['version'],'action':action,'reason':reason},format='json')
        self.assertEqual(response.status_code,expected,response.data);return response.data

    def upload(self,package,kind='drawing',number='GA-001',expected=201):
        image=Image.new('RGB',(50,50),'white');buffer=io.BytesIO();image.save(buffer,'PNG')
        response=self.api.post(self.base+str(package['id'])+'/drawings/',{'version':package['version'],'kind':kind,'drawing_number':number,'drawing_revision':'A','title':'General arrangement' if kind=='drawing' else 'Customer acceptance',
            'file':SimpleUploadedFile('technical.png',buffer.getvalue(),content_type='image/png')},format='multipart')
        self.assertEqual(response.status_code,expected,response.data);return response.data

    def release(self,package):
        package=self.action(self.action(package,'submit'),'approve')
        if package['customer_approval_required']:
            package=self.upload(package,'evidence','CUSTOMER-001');package=self.action(package,'customer_approve')
        return self.action(package,'release')

    def test_order_drawings_review_customer_evidence_and_release(self):
        draft=self.create();self.action(draft,'submit',400)
        draft=self.upload(draft)
        approved=self.action(self.action(draft,'submit'),'approve')
        self.action(approved,'release',400);self.action(approved,'customer_approve',400)
        approved=self.upload(approved,'evidence','CUSTOMER-001')
        released=self.action(self.action(approved,'customer_approve'),'release')
        self.assertEqual(released['status'],'released')
        self.assertTrue(released['customer_approval_reference'])
        plan=self.api.get(self.base+str(released['id'])+'/plan/').data
        self.assertEqual(plan['output_quantity'],'2.000')
        self.assertEqual(Decimal(plan['results'][0]['required_quantity']),Decimal('210.000'))
        self.assertEqual(self.api.patch(self.base+str(released['id'])+'/',{'version':released['version'],'title':'Bad'},format='json').status_code,400)
        self.upload(released,expected=400)

    def test_standard_bom_internal_release_and_order_template_copy(self):
        standard=self.create(kind='standard',order_line=None,design_required=False,design_waiver='Existing approved cooler design',output_item=self.output.pk)
        released=self.release(standard)
        self.assertFalse(released['customer_approval_required'])
        copied=self.create(template=released['id'],lines=[])
        self.assertEqual(len(copied['lines']),1)
        self.assertEqual(copied['lines'][0]['quantity'],'100.000')
        self.assertEqual(copied['template'],released['id'])
        self.assertEqual(copied['status'],'draft')

    def test_revision_keeps_old_release_until_replacement_and_requires_fresh_approval(self):
        old=self.release(self.upload(self.create()))
        new=self.action(old,'revise')
        self.assertEqual(Package.objects.get(pk=old['id']).status,'released')
        self.assertEqual(new['revision'],2)
        self.assertEqual(new['customer_approval_reference'],'')
        self.assertEqual([d['kind'] for d in new['drawings']],['drawing'])
        released=self.release(new)
        self.assertEqual(Package.objects.get(pk=old['id']).status,'superseded')
        self.assertEqual(released['status'],'released')
        self.assertEqual(Package.objects.filter(status='released',order_line=self.order_line).count(),1)

    def test_nested_make_components_and_circular_bom_rejected(self):
        sub=self.release(self.create(kind='standard',order_line=None,output_item=self.sub.pk,design_required=False,design_waiver='Standard fabricated frame',lines=[{'item':self.raw.pk,'quantity':'10','supply_route':'buy'}]))
        main=self.create(lines=[{'item':self.sub.pk,'quantity':'2','supply_route':'make','child_bom':sub['id']}])
        plan=self.api.get(self.base+str(main['id'])+'/plan/').data
        self.assertEqual(plan['count'],2)
        self.assertEqual(Decimal(plan['results'][1]['required_quantity']),Decimal('40'))
        # A future revision cannot recursively contain its own output through a released parent.
        output_standard=self.release(self.create(kind='standard',order_line=None,output_item=self.output.pk,variant='assembly',design_required=False,design_waiver='Existing design',lines=[{'item':self.sub.pk,'quantity':'1','supply_route':'make','child_bom':sub['id']}]))
        revision=self.action(sub,'revise')
        payload=self.payload(kind='standard',order_line=None,output_item=self.sub.pk,design_required=False,design_waiver='Revised',lines=[{'item':self.output.pk,'quantity':'1','supply_route':'make','child_bom':output_standard['id']}])
        payload['version']=revision['version']
        edited=self.api.patch(self.base+str(revision['id'])+'/',payload,format='json')
        self.assertEqual(edited.status_code,200,edited.data)
        self.action(edited.data,'submit',400)

    def test_wrong_units_inactive_items_and_cross_tenant_references(self):
        invalid=Item.objects.create(manufacturer=self.other_tenant,code='OTHER',name='Other item',unit='KG',item_type='raw',supply_route='buy')
        for changes in [{'output_item':self.raw.pk},{'lines':[{'item':invalid.pk,'quantity':'1','supply_route':'buy'}]}, {'lines':[{'item':self.output.pk,'quantity':'1','supply_route':'make'}]}]:
            response=self.api.post(self.base,self.payload(**changes),format='json');self.assertEqual(response.status_code,400,response.data)
        self.order_line.unit='KG';self.order_line.save()
        self.assertEqual(self.api.post(self.base,self.payload(),format='json').status_code,400)

    def test_drawings_protected_withdrawal_and_reapproval_after_correction(self):
        draft=self.upload(self.create());drawing=draft['drawings'][0]
        url=self.base+str(draft['id'])+'/drawings/'+str(drawing['id'])+'/'
        download=self.api.get(url);self.assertEqual(download.status_code,200);b''.join(download.streaming_content)
        withdrawn=self.api.post(url+'withdraw/',{'version':draft['version'],'reason':'Wrong GA layout'},format='json')
        self.assertEqual(withdrawn.status_code,200,withdrawn.data)
        self.action(withdrawn.data,'submit',400)
        current=self.upload(withdrawn.data,number='GA-002')
        approved=self.action(self.action(current,'submit'),'approve')
        approved=self.upload(approved,'evidence','APP-01')
        corrected=self.action(approved,'withdraw')
        self.assertTrue([f for f in corrected['drawings'] if f['kind']=='evidence'][0]['withdrawn'])
        approved=self.action(self.action(corrected,'submit'),'approve')
        self.action(approved,'customer_approve',400)
        self.api.force_authenticate(self.other);self.assertEqual(self.api.get(url).status_code,404)

    def test_duplicate_packages_stale_actions_permissions_and_pagination(self):
        draft=self.create()
        self.assertEqual(self.api.post(self.base,self.payload(),format='json').status_code,400)
        self.assertEqual(self.api.post(self.base+str(draft['id'])+'/actions/',{'version':999,'action':'submit'},format='json').status_code,409)
        self.assertEqual(self.api.get(self.base+'?page_size=100').status_code,400)
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(self.base).status_code,200)
        self.assertEqual(self.api.post(self.base,self.payload(),format='json').status_code,403)
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.get(self.base+str(draft['id'])+'/').status_code,404)

    def test_empty_bom_waiver_and_material_overflow_are_rejected(self):
        draft=self.create(lines=[],design_required=False,design_waiver='')
        self.action(draft,'submit',400)
        cancelled=self.action(draft,'cancel')
        self.assertEqual(cancelled['status'],'cancelled')
        draft=self.create(output_quantity='.001',lines=[{'item':self.raw.pk,'quantity':'999999999','supply_route':'buy'}],design_required=False,design_waiver='Standard')
        self.action(draft,'submit',400)

    def test_tracker_waits_for_all_order_lines_to_release(self):
        tracker=WorkOrder.objects.create(manufacturer=self.tenant,reference='ENGINEERING-TRACKER',customer='Buyer',product='Crane',
            stages=['Enquiry','Quotation','Sales order','Sales order confirmation','Designing / GA drawings','Bill of materials','Procurement'],stage_index=3)
        self.order.tracking_order=tracker;self.order.save()
        second=SalesLine.objects.create(manufacturer=self.tenant,document=self.order,position=2,description='Second crane',unit='NOS',quantity=1)
        first=self.create(design_required=False,design_waiver='Existing standard design',customer_approval_required=False)
        tracker.refresh_from_db();self.assertEqual(tracker.stage_index,4)
        self.release(first);tracker.refresh_from_db();self.assertEqual(tracker.stage_index,4)
        next_package=self.create(order_line=second.pk,design_required=False,design_waiver='Existing design',customer_approval_required=False)
        self.release(next_package);tracker.refresh_from_db();self.assertEqual(tracker.stage_index,5)

    def test_unreadable_upload_and_illegal_transitions_are_atomic(self):
        draft=self.create()
        self.action(draft,'approve',400);self.action(draft,'release',400)
        response=self.api.post(self.base+str(draft['id'])+'/drawings/',{'version':draft['version'],'kind':'drawing','drawing_number':'BAD','drawing_revision':'A','title':'Bad',
            'file':SimpleUploadedFile('pretend.pdf',b'%PDF-not-readable',content_type='application/pdf')},format='multipart')
        self.assertEqual(response.status_code,400)
        self.assertEqual(Drawing.objects.count(),0)
        self.assertEqual(Package.objects.get(pk=draft['id']).version,0)

    def test_raw_rls_composite_links_and_frozen_release(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL required')
        released=self.release(self.upload(self.create()))
        with connection.cursor() as cursor:
            cursor.execute('CREATE ROLE engineering_test_runtime NOLOGIN')
            cursor.execute('GRANT USAGE ON SCHEMA public TO engineering_test_runtime')
            cursor.execute('GRANT SELECT ON core_manufacturer,core_membership,auth_user,core_manufacturerrole,core_manufacturerentitlement,"ManufacturingMasters_item","Commercial_document","Commercial_line" TO engineering_test_runtime')
            for table in ['package','bomline','drawing','event','numbersequence']:
                cursor.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON "ManufacturingEngineering_{table}" TO engineering_test_runtime')
            cursor.execute('GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO engineering_test_runtime')
            cursor.execute('SET LOCAL ROLE engineering_test_runtime')
        set_context(None,None);self.assertEqual(Package.objects.count(),0)
        set_context(self.admin.pk,self.tenant.pk);self.assertEqual(Package.objects.count(),1)
        with self.assertRaises(DatabaseError),transaction.atomic(): Package.objects.filter(pk=released['id']).update(title='Tampered')
        with self.assertRaises(DatabaseError),transaction.atomic(): Package.objects.filter(pk=released['id']).update(status='draft')
        self.assertEqual(BOMLine.objects.update(quantity=999),0)
        self.assertEqual(Event.objects.update(reason='Tampered'),0)
        with self.assertRaises(DatabaseError),transaction.atomic(): Drawing.objects.filter(package_id=released['id']).update(title='Tampered file')
        set_context(self.other.pk,self.other_tenant.pk);self.assertEqual(Package.objects.count(),0)
        with self.assertRaises(DatabaseError),transaction.atomic():
            p=Package.objects.create(manufacturer=self.other_tenant,created_by=self.other,kind='standard',reference='CROSS',output_item=self.output,title='Cross')
            with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        with connection.cursor() as cursor:cursor.execute('RESET ROLE')
