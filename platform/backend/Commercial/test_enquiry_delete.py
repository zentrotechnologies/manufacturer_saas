from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from core.models import Membership
from core.testing import licensed_manufacturer
from .models import Document, Event


class EnquiryDeleteAndValidityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tenant=licensed_manufacturer(name='Deletion fixture',slug='delete-fixture',industry='Assembly')
        cls.foreign=licensed_manufacturer(name='Foreign deletion fixture',slug='delete-foreign',industry='Assembly')
        users=get_user_model();cls.admin=users.objects.create_user(username='delete-admin');cls.employee=users.objects.create_user(username='delete-worker');cls.other=users.objects.create_user(username='delete-other')
        Membership.objects.create(manufacturer=cls.tenant,user=cls.admin,role='admin')
        Membership.objects.create(manufacturer=cls.tenant,user=cls.employee,role='employee')
        Membership.objects.create(manufacturer=cls.foreign,user=cls.other,role='admin')

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin);self.root='/api/Commercial/delete-fixture/documents/'

    def create(self):
        payload={'kind':'enquiry','customer_name':'Blue Star synthetic','subject':'Synthetic girder requirement',
            'customer_phone':'+919000000000','document_date':str(timezone.localdate()),'currency':'INR',
            'billing_address':'Synthetic billing address','shipping_address':'Synthetic delivery address',
            'payment_terms':'Agreed synthetic terms','delivery_terms':'Agreed synthetic delivery',
            'items':[{'description':'Synthetic girder','quantity':'1.000','unit':'NOS','unit_price':'100.00','discount_percent':'0','tax_percent':'18'}]}
        r=self.api.post(self.root,payload,format='json');self.assertEqual(r.status_code,201,r.data);return r.json()['data']

    def action(self,d,action,reason='Synthetic workflow decision reference'):
        return self.api.post(self.root+str(d['id'])+'/actions/',{'version':d['version'],'action':action,'reason':reason},format='json')

    def delete(self,d,reason='Duplicate unused enquiry entered during setup'):
        return self.api.delete(self.root+str(d['id'])+'/',{'version':d['version'],'reason':reason},format='json')

    def test_delete_hides_draft_but_retains_lines_history_and_reference(self):
        d=self.create();r=self.delete(d);self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(self.api.get(self.root).json()['data']['count'],0)
        overview=self.api.get('/api/Reports/delete-fixture/overview/').json()['data']
        self.assertEqual(next(m['count'] for m in overview['modules'] if m['key']=='sales'),0)
        rows=self.api.get(self.root+'?status=deleted').json()['data']['results'];self.assertEqual(len(rows),1);self.assertTrue(rows[0]['deleted'])
        stored=Document.objects.get(pk=d['id']);self.assertEqual(stored.reference,d['reference']);self.assertEqual(stored.items.count(),1)
        self.assertEqual(stored.events.filter(action='delete').count(),1)
        self.assertEqual(self.api.get(self.root+str(d['id'])+'/').json()['data']['deleted'],True)

    def test_restore_returns_original_enquiry_to_normal_register(self):
        d=self.create();self.delete(d);d=self.api.get(self.root+str(d['id'])+'/').json()['data']
        result=self.action(d,'restore');self.assertEqual(result.status_code,200,result.data)
        restored=result.json()['data'];self.assertEqual(restored['reference'],d['reference']);self.assertEqual(restored['status'],'draft');self.assertFalse(restored['deleted'])
        self.assertEqual(self.api.get(self.root).json()['data']['count'],1)
        self.assertEqual(self.api.get(self.root+'?status=deleted').json()['data']['count'],0)

    def test_stale_delete_and_short_reason_do_not_change_records(self):
        d=self.create();self.assertEqual(self.delete(d,reason='short').status_code,400)
        self.assertEqual(self.delete({**d,'version':999}).status_code,409)
        self.assertEqual(Document.objects.get(pk=d['id']).status,'draft')

    def test_reviewed_or_previously_submitted_enquiry_cannot_be_deleted(self):
        d=self.create();d=self.action(d,'submit').json()['data'];self.assertEqual(self.delete(d).status_code,400)
        d=self.action(d,'withdraw').json()['data'];self.assertEqual(d['status'],'draft');self.assertFalse(d['can_delete']);self.assertEqual(self.delete(d).status_code,400)

    def test_employee_and_foreign_admin_cannot_delete(self):
        d=self.create();self.api.force_authenticate(self.employee);self.assertEqual(self.delete(d).status_code,403)
        self.api.force_authenticate(self.other);self.assertEqual(self.delete(d).status_code,404)
        self.assertEqual(Document.objects.get(pk=d['id']).status,'draft')

    def test_enquiry_does_not_require_validity_but_quotation_does(self):
        d=self.create();d=self.action(d,'submit').json()['data'];d=self.action(d,'qualify').json()['data'];quote=self.action(d,'convert').json()['data']
        self.assertIsNone(quote['valid_until']);self.assertEqual(self.delete(quote).status_code,400)
        r=self.action(quote,'submit');self.assertEqual(r.status_code,400);self.assertIn('valid_until',r.json()['errors'])
        values={k:quote[k] for k in ['customer_name','subject','document_date','currency','customer_phone','billing_address','shipping_address','payment_terms','delivery_terms']}
        values.update(version=quote['version'],valid_until=str(timezone.localdate()+timedelta(days=14)),items=[{k:quote['items'][0][k] for k in ['description','unit','quantity','unit_price','discount_percent','tax_percent']}])
        r=self.api.patch(self.root+str(quote['id'])+'/',values,format='json');self.assertEqual(r.status_code,200,r.data)
        r=self.action(r.json()['data'],'submit');self.assertEqual(r.status_code,200,r.data);self.assertEqual(r.json()['data']['status'],'submitted')

    def test_delete_rejects_non_object_and_unknown_input(self):
        d=self.create();url=self.root+str(d['id'])+'/'
        self.assertEqual(self.api.delete(url,[],format='json').status_code,400)
        self.assertEqual(self.api.delete(url,{'version':d['version'],'reason':'Synthetic reason for delete request','unexpected':True},format='json').status_code,400)
        self.assertEqual(Document.objects.get(pk=d['id']).status,'draft')
