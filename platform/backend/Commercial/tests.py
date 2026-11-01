from core.testing import licensed_manufacturer
import uuid
import io
import tempfile
from PIL import Image
from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection,transaction,DatabaseError
from django.test import TestCase,override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from core.models import Manufacturer,Membership,Workflow,WorkOrder
from core.tenancy import tenant_scope,set_context
from .models import Document,Line,Event
from .serializers import DocumentInput


class CommercialWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.admin=User.objects.create_user(username='commercial-admin')
        cls.employee=User.objects.create_user(username='commercial-employee')
        cls.other=User.objects.create_user(username='commercial-other')
        cls.tenant=licensed_manufacturer(name='Factory',slug='commercial-test',industry='Engineering')
        cls.other_tenant=licensed_manufacturer(name='Other',slug='commercial-other',industry='Engineering')
        Membership.objects.create(user=cls.admin,manufacturer=cls.tenant,role='admin')
        Membership.objects.create(user=cls.employee,manufacturer=cls.tenant,role='employee')
        Membership.objects.create(user=cls.other,manufacturer=cls.other_tenant,role='admin')
        Workflow.objects.create(manufacturer=cls.tenant,name='Manufacturing',stages=['Enquiry','Quotation','Sales order','Sales order confirmation','Designing / GA drawings'])

    def setUp(self):
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        override=override_settings(MEDIA_ROOT=directory.name);override.enable();self.addCleanup(override.disable)
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.base='/api/Commercial/commercial-test/documents/'

    def payload(self):
        return {'kind':'enquiry','customer_name':'Buyer Ltd','customer_email':'buyer@example.com',
            'subject':'10-ton crane','document_date':str(timezone.localdate()),'billing_address':'Buyer address',
            'shipping_address':'Factory site','payment_terms':'30% advance; balance before dispatch',
            'delivery_terms':'Delivered to site','freight_amount':'10.00',
            'items':[{'description':'Crane','unit':'NOS','quantity':'2.000','unit_price':'100.00','discount_percent':'10.00','tax_percent':'18.00'}]}

    def create(self):
        response=self.api.post(self.base,self.payload(),format='json')
        self.assertEqual(response.status_code,201,response.data)
        return response.data

    def action(self,d,action,expected=200,reason='Reviewed / customer reference'):
        response=self.api.post(self.base+str(d['id'])+'/actions/',{'action':action,'version':d['version'],'reason':reason},format='json')
        self.assertEqual(response.status_code,expected,response.data)
        return response.data

    def edit(self,d,**changes):
        values={key:d[key] for key in DocumentInput.Meta.fields if key in d}
        values.update(changes);values['version']=d['version']
        response=self.api.patch(self.base+str(d['id'])+'/',values,format='json')
        self.assertEqual(response.status_code,200,response.data)
        return response.data

    def quote(self,issued=False):
        enquiry=self.action(self.action(self.create(),'submit'),'qualify')
        quote=self.action(enquiry,'convert')
        quote=self.edit(quote,valid_until=str(timezone.localdate()+timedelta(days=14)))
        if issued: quote=self.action(self.action(self.action(quote,'submit'),'approve'),'issue')
        return quote

    def test_complete_enquiry_to_confirmed_order_and_server_totals(self):
        quote=self.quote(issued=True)
        self.assertEqual(Decimal(quote['total_amount']),Decimal('222.40'))
        accepted=self.action(quote,'accept')
        order=self.action(accepted,'convert')
        order=self.edit(order,customer_po='PO-2026-1',customer_po_date=str(timezone.localdate()),delivery_date=str(timezone.localdate()+timedelta(days=20)))
        order=self.action(self.action(order,'submit'),'approve')
        confirmed=self.action(order,'confirm')
        self.assertEqual(confirmed['status'],'confirmed')
        tracking=WorkOrder.objects.get(pk=confirmed['tracking_order_id'])
        self.assertEqual(tracking.stage_index,3)
        self.assertEqual(Document.objects.count(),3)
        self.assertGreater(Event.objects.count(),10)
        response=self.api.post('/api/commercial-test/orders/'+str(tracking.pk)+'/advance/',{'revision':0},format='json')
        self.assertEqual(response.status_code,400)
        self.action(confirmed,'confirm',400)

    def test_state_skipping_and_direct_order_creation_are_denied(self):
        draft=self.create()
        self.action(draft,'qualify',400)
        self.action(draft,'convert',400)
        payload=self.payload();payload['kind']='sales_order'
        self.assertEqual(self.api.post(self.base,payload,format='json').status_code,400)

    def test_submission_requires_contact_pricing_and_commercial_terms(self):
        quote=self.quote()
        quote=self.edit(quote,payment_terms='')
        self.action(quote,'submit',400)
        self.assertEqual(Document.objects.get(pk=quote['id']).status,'draft')

    def test_invalid_line_values_fail_without_creating_records(self):
        for field,value in [('quantity','0'),('discount_percent','101'),('tax_percent','-1'),('description','')]:
            payload=self.payload();payload['items'][0][field]=value
            self.assertEqual(self.api.post(self.base,payload,format='json').status_code,400)
        self.assertEqual(Document.objects.count(),0)

    def test_stale_save_and_action_rejected(self):
        draft=self.create();updated=self.edit(draft,notes='New note')
        response=self.api.post(self.base+str(draft['id'])+'/actions/',{'action':'submit','version':draft['version']},format='json')
        self.assertEqual(response.status_code,409)
        values=self.payload();values.pop('kind');values['version']=draft['version']
        self.assertEqual(self.api.patch(self.base+str(draft['id'])+'/',values,format='json').status_code,409)
        self.assertEqual(Document.objects.get(pk=draft['id']).notes,'New note')

    def test_revision_preserves_original_and_requires_new_acceptance(self):
        quote=self.quote(issued=True)
        revision=self.action(quote,'revise')
        original=Document.objects.get(pk=quote['id'])
        self.assertEqual(original.status,'superseded')
        self.assertEqual(original.total_amount,Decimal('222.40'))
        self.assertEqual(revision['revision_number'],2)
        self.assertEqual(revision['status'],'draft')
        self.assertEqual(revision['revision_of_reference'],quote['reference'])
        self.action(revision,'convert',400)

    def test_expired_quote_and_missing_acceptance_evidence_rejected(self):
        quote=self.quote(issued=True)
        self.action(quote,'accept',400,reason='')
        Document.objects.filter(pk=quote['id']).update(valid_until=timezone.localdate()-timedelta(days=1))
        self.action(quote,'accept',400)

    def test_conversion_does_not_duplicate_and_downstream_blocks_cancel(self):
        enquiry=self.action(self.action(self.create(),'submit'),'qualify')
        first=self.action(enquiry,'convert')
        current=self.api.get(self.base+str(enquiry['id'])+'/').data
        second=self.action(current,'convert')
        self.assertEqual(first['id'],second['id'])
        self.action(current,'cancel',400)

    def test_rejection_and_withdrawal_require_reasons(self):
        submitted=self.action(self.create(),'submit')
        self.action(submitted,'reject',400,reason='')
        rejected=self.action(submitted,'reject')
        reopened=self.action(rejected,'reopen')
        self.assertEqual(reopened['status'],'draft')
        submitted=self.action(reopened,'submit')
        withdrawn=self.action(submitted,'withdraw')
        self.assertEqual(withdrawn['status'],'draft')

    def test_employee_read_only_and_cross_tenant_access(self):
        draft=self.create()
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(self.base+str(draft['id'])+'/').status_code,200)
        self.assertEqual(self.api.post(self.base,self.payload(),format='json').status_code,403)
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.get(self.base+str(draft['id'])+'/').status_code,404)

    def test_sales_order_review_requires_po_and_matches_accepted_quote(self):
        accepted=self.action(self.quote(issued=True),'accept')
        order=self.action(accepted,'convert')
        self.action(order,'submit',400)
        order=self.edit(order,customer_po='PO1',customer_po_date=str(timezone.localdate()),delivery_date=str(timezone.localdate()+timedelta(days=5)))
        changed=[{**line,'unit_price':'110.00'} for line in order['items']]
        order=self.edit(order,items=changed)
        self.action(order,'submit',400)

    def test_paginated_register_and_invalid_attachment(self):
        for _ in range(11):self.create()
        result=self.api.get(self.base+'?page=2&page_size=10').data
        self.assertEqual(result['count'],11);self.assertEqual(len(result['results']),1)
        draft=result['results'][0]
        response=self.api.post(self.base+str(draft['id'])+'/attachments/',{'file':SimpleUploadedFile('fake.pdf',b'not a pdf')},format='multipart')
        self.assertEqual(response.status_code,400)

    def test_supporting_evidence_upload_preserves_issued_document_and_is_protected(self):
        quote=self.quote(issued=True)
        buffer=io.BytesIO();Image.new('RGB',(100,100),'white').save(buffer,'PNG')
        response=self.api.post(self.base+str(quote['id'])+'/attachments/',{'file':SimpleUploadedFile('acceptance.png',buffer.getvalue(),content_type='image/png')},format='multipart')
        self.assertEqual(response.status_code,201,response.data)
        self.assertEqual(response.data['status'],'issued')
        self.assertEqual(response.data['total_amount'],quote['total_amount'])
        attachment=response.data['attachments'][0]
        url=self.base+str(quote['id'])+'/attachments/'+str(attachment['id'])+'/'
        download=self.api.get(url)
        self.assertEqual(download.status_code,200)
        self.assertTrue(b''.join(download.streaming_content).startswith(b'\x89PNG'))
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.get(url).status_code,404)

    def test_oversized_financial_values_are_rejected_without_partial_document(self):
        payload=self.payload();payload['items'][0].update(quantity='999999999.999',unit_price='9999999999.99')
        self.assertEqual(self.api.post(self.base,payload,format='json').status_code,400)
        self.assertEqual(Document.objects.count(),0)


@skipUnless(connection.vendor=='postgresql','PostgreSQL required')
class CommercialDatabaseIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user=get_user_model().objects.create_user(username='commercial-rls')
        cls.tenant=licensed_manufacturer(name='One',slug='commercial-one',industry='Engineering')
        cls.other=licensed_manufacturer(name='Two',slug='commercial-two',industry='Engineering')
        Membership.objects.create(user=cls.user,manufacturer=cls.tenant,role='admin')
        cls.first=Document.objects.create(manufacturer=cls.tenant,created_by=cls.user,kind='enquiry',reference='ONE',customer_name='Buyer',subject='Test')
        cls.second=Document.objects.create(manufacturer=cls.other,created_by=cls.user,kind='enquiry',reference='TWO',customer_name='Other',subject='Test')
        cls.role='commercial_test_'+uuid.uuid4().hex[:12]
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE ROLE {cls.role} NOLOGIN NOSUPERUSER NOBYPASSRLS')
            cursor.execute(f'GRANT USAGE ON SCHEMA public TO {cls.role}')
            cursor.execute(f'GRANT SELECT ON auth_user,core_membership,core_manufacturer,core_manufacturerrole,core_manufacturerentitlement TO {cls.role}')
            cursor.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON "Commercial_document","Commercial_line","Commercial_event" TO {cls.role}')
            cursor.execute(f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO {cls.role}')

    def setUp(self):
        with connection.cursor() as cursor:cursor.execute(f'SET LOCAL ROLE {self.role}')
        set_context()

    def tearDown(self):
        with connection.cursor() as cursor:cursor.execute('RESET ROLE')

    def test_unscoped_and_cross_tenant_queries_fail_closed(self):
        self.assertEqual(Document.objects.count(),0)
        with tenant_scope(self.user.pk,self.tenant.pk):
            self.assertEqual(list(Document.objects.values_list('reference',flat=True)),['ONE'])
        with tenant_scope(self.user.pk,self.other.pk):self.assertEqual(Document.objects.count(),0)

    def test_cross_tenant_children_and_sources_are_rejected(self):
        with tenant_scope(self.user.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():
                Line.objects.create(manufacturer=self.tenant,document=self.second,position=1,description='Bad',quantity=1)
            with self.assertRaises(DatabaseError),transaction.atomic():
                Document.objects.create(manufacturer=self.tenant,created_by=self.user,kind='quotation',reference='BAD',customer_name='Buyer',subject='Test',source=self.second)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')

    def test_history_is_append_only_even_if_table_update_permission_is_granted(self):
        with tenant_scope(self.user.pk,self.tenant.pk):
            event=Event.objects.create(manufacturer=self.tenant,document=self.first,actor=self.user,action='created',status='draft')
            self.assertEqual(Event.objects.filter(pk=event.pk).update(reason='Tampered'),0)
            self.assertEqual(Event.objects.filter(pk=event.pk).delete()[0],0)
