import uuid
from unittest.mock import patch
from django.core import mail
from django.test import override_settings
from django.db import connection,transaction
from core.tenancy import tenant_scope
from .tests import CommercialWorkflowTests
from .models import QuotationEmail,Document
from .emailing import drain

@override_settings(QUOTATION_EMAIL_ENABLED=True,EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',DEBUG=True)
class QuotationEmailTests(CommercialWorkflowTests):
 def approved(self):return self.action(self.action(self.quote(),'submit'),'approve')
 def enqueue(self,quote,**changes):
  data={'version':quote['version'],'client_request_id':str(uuid.uuid4()),'reason':'Customer requested approved quotation by email.','resend':False,**changes}
  return self.api.post(self.base+str(quote['id'])+'/emails/',data,format='json'),data
 def test_approved_queue_is_idempotent_and_draft_blocked(self):
  draft=self.quote();response,_=self.enqueue(draft);self.assertEqual(response.status_code,400,response.data)
  approved=self.action(self.action(draft,'submit'),'approve');response,data=self.enqueue(approved);self.assertEqual(response.status_code,202,response.data)
  again,_=self.enqueue(approved,**data);self.assertEqual(again.status_code,202,again.data);self.assertEqual(again.data['id'],response.data['id']);self.assertEqual(QuotationEmail.objects.count(),1)
 def test_local_delivery_has_full_snapshot_and_does_not_mark_real_issue(self):
  quote=self.approved();response,_=self.enqueue(quote);self.assertEqual(response.status_code,202,response.data)
  result=drain();self.assertEqual(result['processed'],1);self.assertEqual(len(mail.outbox),1);self.assertEqual(mail.outbox[0].to,['buyer@example.com']);self.assertIn(quote['reference'],mail.outbox[0].subject);self.assertEqual(len(mail.outbox[0].attachments),1)
  self.assertEqual(QuotationEmail.objects.get().status,'local_saved');self.assertEqual(Document.objects.get(pk=quote['id']).status,'approved')
  self.assertEqual(drain()['processed'],0)
 def test_transport_failure_is_uncertain_and_never_auto_retried(self):
  quote=self.approved();self.enqueue(quote)
  with patch('Commercial.emailing.EmailMultiAlternatives.send',side_effect=OSError('private transport diagnostic')):drain()
  self.assertEqual(QuotationEmail.objects.get().status,'uncertain');self.assertEqual(drain()['processed'],0)
  response,_=self.enqueue(quote);self.assertEqual(response.status_code,400,response.data)
  response,_=self.enqueue(quote,resend=True);self.assertEqual(response.status_code,202,response.data)
 def test_permissions_and_superseded_source_guard(self):
  quote=self.approved();self.api.force_authenticate(self.employee);response,_=self.enqueue(quote);self.assertEqual(response.status_code,403)
  self.api.force_authenticate(self.admin);self.enqueue(quote)
  self.action(quote,'withdraw',reason='Need correction before external issue.');self.assertEqual(drain()['processed'],1);self.assertEqual(QuotationEmail.objects.get().status,'skipped')
 def test_runtime_outbox_immutability(self):
  if connection.vendor!='postgresql':self.skipTest('PostgreSQL guard')
  quote=self.approved();response,_=self.enqueue(quote)
  with transaction.atomic():
   with connection.cursor() as c:
    c.execute('SELECT current_database()');assert c.fetchone()[0].startswith('test_');role = 'commercial_mail_test_' + uuid.uuid4().hex[:12]
    c.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS')
    c.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
    c.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {role}')
    c.execute(f'SET LOCAL ROLE {role}')
   with tenant_scope(self.admin.pk,self.tenant.pk):self.assertEqual(QuotationEmail.objects.count(),1)
