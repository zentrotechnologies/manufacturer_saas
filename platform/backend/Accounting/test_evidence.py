import hashlib,io,tempfile,uuid
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection,transaction,DatabaseError,IntegrityError
from django.test import TestCase,TransactionTestCase,override_settings
from core.tenancy import tenant_scope
from . import test_journals as journal_tests
from .models import Evidence,EvidenceWithdrawal


class EvidenceTests(TestCase):
    setUpTestData=classmethod(journal_tests.JournalDraftTests.setUpTestData.__func__)
    configuration=journal_tests.JournalDraftTests.configuration
    values=journal_tests.JournalDraftTests.values
    create=journal_tests.JournalDraftTests.create

    def setUp(self):
        self.media=tempfile.TemporaryDirectory(prefix='accounting_evidence_test_');self.addCleanup(self.media.cleanup)
        self.settings_override=override_settings(MEDIA_ROOT=self.media.name);self.settings_override.enable();self.addCleanup(self.settings_override.disable)
        journal_tests.JournalDraftTests.setUp(self);self.draft=self.create();self.url=self.base+str(self.draft['id'])+'/evidence/'

    def image(self,name='invoice.jpg'):
        buffer=io.BytesIO();Image.new('RGB',(8,8),'blue').save(buffer,format='PNG')
        return SimpleUploadedFile(name,buffer.getvalue(),content_type='image/svg+xml')

    def upload_values(self,**changes):
        values={'journal_version':0,'reference':'EVIDENCE-001','revision':'A','title':'Synthetic supporting invoice','reason':'Attach synthetic evidence for controlled journal testing','client_request_id':str(uuid.uuid4()),'file':self.image()}
        values.update(changes);return values

    def upload(self,**changes):
        result=self.api.post(self.url,self.upload_values(**changes),format='multipart');self.assertEqual(result.status_code,201,result.data);return result.data['document']

    def files(self):return [path for path in Path(self.media.name).rglob('*') if path.is_file()]

    def test_valid_normalized_upload_integrity_download_and_retained_withdrawal(self):
        document=self.upload();self.assertNotIn('file',document);self.assertEqual(document['content_type'],'image/png')
        response=self.api.get(self.url+str(document['id'])+'/download/')
        self.assertEqual(response.status_code,200);body=b''.join(response.streaming_content)
        self.assertEqual(hashlib.sha256(body).hexdigest(),document['sha256'])
        self.assertEqual(response['Cache-Control'],'private, no-store');self.assertIn('invoice.png',response['Content-Disposition'])
        withdrawal={'journal_version':0,'reason':'Withdraw incorrect synthetic supporting document, retain original','client_request_id':str(uuid.uuid4())}
        url=self.url+str(document['id'])+'/withdraw/'
        result=self.api.post(url,withdrawal,format='json');self.assertEqual(result.status_code,200,result.data)
        self.assertTrue(result.data['document']['withdrawn']);self.assertEqual(result.data['document']['withdrawal']['reason'],withdrawal['reason'])
        self.assertTrue(self.api.post(url,withdrawal,format='json').data['replayed'])
        self.assertEqual(self.api.post(url,{**withdrawal,'reason':'Changed reason with reused request identifier'},format='json').status_code,409)
        self.assertEqual(self.api.get(self.url+'?state=active').data['count'],0)
        self.assertEqual(self.api.get(self.url+'?state=withdrawn').data['count'],1)
        self.assertEqual(self.api.get(self.url+str(document['id'])+'/download/').status_code,200)
        self.assertEqual(len(self.files()),1)

    def test_upload_retry_is_exact_and_writes_one_file(self):
        values=self.upload_values();request_id=values['client_request_id']
        first=self.api.post(self.url,values,format='multipart');self.assertEqual(first.status_code,201,first.data)
        retry=self.api.post(self.url,self.upload_values(client_request_id=request_id),format='multipart')
        self.assertEqual(retry.status_code,200,retry.data);self.assertTrue(retry.data['replayed'])
        conflict=self.api.post(self.url,self.upload_values(client_request_id=request_id,title='Changed document title'),format='multipart')
        self.assertEqual(conflict.status_code,409)
        self.assertEqual((Evidence.objects.count(),len(self.files())),(1,1))

    def test_invalid_files_fields_stale_versions_and_duplicate_identity_write_nothing(self):
        cases=[{'journal_version':1},{'title':'x'},{'unexpected':True},{'sha256':'0'*64},
            {'file':SimpleUploadedFile('script.svg',b'<svg onload="alert(1)"></svg>',content_type='image/png')},
            {'file':SimpleUploadedFile('bad.pdf',b'%PDF-1.7\ninvalid',content_type='application/pdf')},
            {'file':SimpleUploadedFile('large.png',b'x'*10485761,content_type='image/png')}]
        for changes in cases:
            expected=409 if changes.get('journal_version')==1 else 400
            self.assertEqual(self.api.post(self.url,self.upload_values(**changes),format='multipart').status_code,expected)
        self.assertEqual((Evidence.objects.count(),len(self.files())),(0,0))
        self.upload()
        self.assertEqual(self.api.post(self.url,self.upload_values(reference='evidence-001',revision='a'),format='multipart').status_code,400)
        self.assertEqual((Evidence.objects.count(),len(self.files())),(1,1))

    def test_failed_metadata_save_removes_only_new_file(self):
        document=self.upload();original=self.files()[0];original_hash=hashlib.sha256(original.read_bytes()).hexdigest()
        with patch('Accounting.evidence.Evidence.objects.create',side_effect=IntegrityError('Synthetic metadata failure')):
            response=self.api.post(self.url,self.upload_values(reference='FAIL-002'),format='multipart')
        self.assertEqual(response.status_code,409)
        self.assertEqual((Evidence.objects.count(),len(self.files())),(1,1))
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(),original_hash)
        self.assertEqual(Evidence.objects.get(pk=document['id']).sha256,original_hash)

    def test_private_download_tenant_permissions_and_tampered_file_rejection(self):
        document=self.upload();url=self.url+str(document['id'])+'/download/'
        for user,status in [(self.employee,403),(self.other,404),(self.platform,404)]:
            self.api.force_authenticate(user)
            self.assertEqual(self.api.get(self.url).status_code,status);self.assertEqual(self.api.get(url).status_code,status)
            self.assertEqual(self.api.post(self.url,self.upload_values(),format='multipart').status_code,status)
        self.api.force_authenticate(self.admin)
        self.files()[0].write_bytes(b'Tampered synthetic content')
        result=self.api.get(url);self.assertEqual(result.status_code,400);self.assertIn('integrity',str(result.data))

    def test_evidence_register_pagination_and_unknown_filter(self):
        for index in range(11):self.upload(reference=f'EVIDENCE-{index:03}')
        result=self.api.get(self.url+'?page=2').data
        self.assertEqual((result['count'],result['pages'],len(result['results'])),(11,2,1))
        self.assertEqual(self.api.get(self.url+'?state=invalid').status_code,400)

    def test_readable_pdf_supported_and_encrypted_or_multiple_files_rejected(self):
        from pypdf import PdfWriter
        writer=PdfWriter();writer.add_blank_page(width=100,height=100);buffer=io.BytesIO();writer.write(buffer)
        result=self.upload(file=SimpleUploadedFile('support.pdf',buffer.getvalue(),content_type='text/plain'))
        self.assertEqual(result['content_type'],'application/pdf')
        writer.encrypt('Synthetic-test-password');buffer=io.BytesIO();writer.write(buffer)
        self.assertEqual(self.api.post(self.url,self.upload_values(reference='ENCRYPTED',file=SimpleUploadedFile('encrypted.pdf',buffer.getvalue())),format='multipart').status_code,400)
        self.assertEqual(self.api.post(self.url,self.upload_values(reference='MULTIPLE',file=[self.image(),self.image()]),format='multipart').status_code,400)
        self.assertEqual((Evidence.objects.count(),len(self.files())),(1,1))

    def test_retained_file_limit_is_enforced_by_service_and_database(self):
        for index in range(40):self.upload(reference=f'CAP-{index:03}')
        self.assertEqual(self.api.post(self.url,self.upload_values(reference='CAP-OVERFLOW'),format='multipart').status_code,409)
        self.assertEqual((Evidence.objects.count(),len(self.files())),(40,40))
        if connection.vendor=='postgresql':
            item=Evidence.objects.first()
            values={field.attname:getattr(item,field.attname) for field in Evidence._meta.concrete_fields if field.name not in ['id','file','created_at']}
            values.update(file=item.file.name,reference='RAW-OVERFLOW',client_request_id=uuid.uuid4())
            with tenant_scope(self.admin.pk,self.tenant.pk),self.assertRaises(DatabaseError),transaction.atomic():Evidence.objects.create(**values)

    def test_database_metadata_and_withdrawals_are_append_only(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL guards')
        document=self.upload()
        response=self.api.post(self.url+str(document['id'])+'/withdraw/',{'journal_version':0,'reason':'Retain synthetic withdrawal audit permanently','client_request_id':str(uuid.uuid4())},format='json');self.assertEqual(response.status_code,200,response.data)
        with tenant_scope(self.admin.pk,self.tenant.pk):
            for operation in [lambda:Evidence.objects.all().update(title='Rewrite evidence'),lambda:Evidence.objects.all().delete(),
                lambda:EvidenceWithdrawal.objects.all().update(reason='Rewrite withdrawal'),lambda:EvidenceWithdrawal.objects.all().delete()]:
                with self.assertRaises(DatabaseError),transaction.atomic():operation()

    def test_actual_restricted_role_upload_and_unscoped_metadata_isolation(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL RLS')
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            document=self.upload()
            self.assertEqual(self.api.get(self.url+str(document['id'])+'/download/').status_code,200)
            with tenant_scope('',''):self.assertEqual(Evidence.objects.count(),0)
            with tenant_scope(self.employee.pk,self.tenant.pk):self.assertEqual(Evidence.objects.count(),0)
            with tenant_scope(self.admin.pk,self.tenant.pk):
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE');cursor.execute('SET CONSTRAINTS ALL DEFERRED')
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')


class EvidenceCommitFailureTests(TransactionTestCase):
    configuration=EvidenceTests.configuration
    values=EvidenceTests.values
    create=EvidenceTests.create
    image=EvidenceTests.image
    upload_values=EvidenceTests.upload_values
    files=EvidenceTests.files

    def setUp(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL commit failure')
        EvidenceTests.setUpTestData.__func__(self.__class__)
        EvidenceTests.setUp(self)

    def test_outer_request_commit_failure_removes_new_file_and_metadata(self):
        with patch.object(connection,'_commit',side_effect=DatabaseError('Synthetic commit failure')):
            with self.assertRaises(DatabaseError):self.api.post(self.url,self.upload_values(),format='multipart')
        self.assertEqual(Evidence.objects.count(),0);self.assertEqual(self.files(),[])
