from datetime import date,timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase,override_settings
from django.db import connection,transaction,DatabaseError
from django.utils import timezone
from rest_framework.test import APIClient
from core.testing import licensed_manufacturer
from core.models import Membership
from core.tenancy import tenant_scope
from .models import Profile,ReportingLine,Joining,PayrollRun,PayrollEntry,AttendanceCorrection,HREvent

class WorkforceTests(TestCase):
 @classmethod
 def setUpTestData(cls):
  cls.factory=licensed_manufacturer(name='HR factory',slug='hr-tests',industry='Manufacturing')
  cls.foreign=licensed_manufacturer(name='Foreign HR',slug='hr-foreign',industry='Manufacturing')
  cls.users=[];cls.members=[]
  for n,role in [('maker','admin'),('reviewer','admin'),('worker','employee'),('manager','employee')]:
   user=get_user_model().objects.create_user(username='hr-'+n,email=n+'@example.test',password='Test-Password-741!');cls.users.append(user)
   member=Membership.objects.create(manufacturer=cls.factory,user=user,role=role);cls.members.append(member)
   Profile.objects.filter(membership=member).update(employee_code='EMP-'+n,designation='Test position',joined_on=date(2026,1,1))
  cls.maker,cls.reviewer,cls.worker,cls.manager=cls.members
  ReportingLine.objects.create(manufacturer=cls.factory,employee=Profile.objects.get(membership=cls.worker),manager=cls.manager,assigned_by=cls.users[0])
 def setUp(self):self.api=APIClient();self.api.force_authenticate(self.users[0]);self.root='/api/People/hr-tests/workforce/'
 def post(self,path,data,status=201):
  response=self.api.post(self.root+path,data,format='json');self.assertEqual(response.status_code,status,response.data);return response.data
 def joining(self):return self.post('joining/',{'employee':self.worker.pk,'joining_date':'2026-01-01','notes':'Verified employee joining details.','reason':'Create employee joining checklist.','checklist':[{'name':'Safety induction','required':True,'completed':True,'evidence_category':'','note':'Recorded safety orientation.'}]})
 def complete(self):
  obj=self.joining();return self.post(f'joining/{obj["id"]}/',{'action':'complete','version':obj['version'],'reason':'All joining checks verified.'},200)
 def policy(self):return self.post('policies/',{'name':'Explicit test payroll policy','effective_from':'2026-01-01','divisor':26,'shift_minutes':480,'weekly_off':'Sunday only (test policy)','overtime_hourly_rate':'100.00','leave_rule':'Paid days require explicit HR attestation.','late_rule':'Manual review; no automatic deductions.','statutory_rule':'Accountant supplies explicit statutory deductions.','approval_note':'Synthetic policy for isolated tests only.'})
 def make_run(self):
  self.complete();policy=self.policy();return self.post('payroll/',{'period':'2026-02-01','policy':policy['id'],'notes':'February test payroll calculation.'})
 def add_entry(self,run,**changes):return self.post(f'payroll/{run["id"]}/entries/',{'version':run['version'],'employee':self.worker.pk,'monthly_salary':'26000.00','paid_days':'25.00','overtime_hours':'2.00','additions':[{'name':'Allowance','amount':'50.00'}],'deductions':[{'name':'Manual verified deduction','amount':'1250.00'}],'attendance_note':'Verified paid days against source records.','reason':'Verified salary calculation from HR inputs.',**changes},200)
 def test_joining_completion_and_frozen_details(self):
  obj=self.complete();self.assertEqual(obj['status'],'completed')
  self.post(f'joining/{obj["id"]}/',{'action':'complete','version':obj['version'],'reason':'Attempt duplicate completion.'},400)
  self.assertEqual(HREvent.objects.filter(kind='joining').count(),2)
 def test_required_task_blocks_completion(self):
  obj=self.joining();case=Joining.objects.get(pk=obj['id']);case.checklist[0]['completed']=False
  with tenant_scope(self.maker.user_id,self.factory.pk):case.version+=1;case.save()
  self.post(f'joining/{case.pk}/',{'action':'complete','version':case.version,'reason':'Missing task should block completion.'},400)
 def test_payroll_exact_calculation_independent_approval_and_employee_privacy(self):
  run=self.make_run();run=self.add_entry(run);row=PayrollEntry.objects.get(run_id=run['id']);self.assertEqual(row.gross,Decimal('25250.00'));self.assertEqual(row.net,Decimal('24000.00'))
  self.api.force_authenticate(self.users[2]);self.assertEqual(self.api.get(self.root+'entries/').data['count'],0)
  self.api.force_authenticate(self.users[0]);run=self.post(f'payroll/{run["id"]}/',{'action':'submit','version':run['version'],'reason':'Verified draft ready for review.'},200)
  self.post(f'payroll/{run["id"]}/',{'action':'approve','version':run['version'],'reason':'Maker may not approve own payroll.'},403)
  self.api.force_authenticate(self.users[1]);run=self.post(f'payroll/{run["id"]}/',{'action':'approve','version':run['version'],'reason':'Independent payroll review completed.'},200)
  self.api.force_authenticate(self.users[2]);self.assertEqual(self.api.get(self.root+'entries/').data['count'],1)
  self.assertEqual(self.api.get(self.root+'payroll/').data['count'],0)
 def test_payroll_bounds_and_stale_version(self):
  run=self.make_run();self.post(f'payroll/{run["id"]}/entries/',{'version':run['version'],'employee':self.worker.pk,'monthly_salary':'26000','paid_days':'27','overtime_hours':'0','additions':[],'deductions':[],'attendance_note':'Verified attendance source reference.','reason':'Out of range paid days test.'},400)
  updated=self.add_entry(run);self.add_entry(run) if False else None
  self.post(f'payroll/{run["id"]}/',{'action':'submit','version':run['version'],'reason':'Reject stale payroll version.'},409)
 def test_correction_requires_assigned_manager_and_preserves_source(self):
  self.api.force_authenticate(self.users[2]);arrival=timezone.now()-timedelta(hours=8);departure=timezone.now()-timedelta(hours=1)
  obj=self.post('corrections/',{'work_date':str(timezone.localtime(arrival).date()),'arrival':arrival.isoformat(),'departure':departure.isoformat(),'reason':'Forgot clock-out; request correct interval.'})
  self.post(f'corrections/{obj["id"]}/',{'action':'approve','version':obj['version'],'reason':'Self approval must be denied.'},403)
  self.api.force_authenticate(self.users[0]);self.post(f'corrections/{obj["id"]}/',{'action':'approve','version':obj['version'],'reason':'Admin bypass must be denied.'},403)
  self.api.force_authenticate(self.users[3]);obj=self.post(f'corrections/{obj["id"]}/',{'action':'approve','version':obj['version'],'reason':'Assigned manager verified attendance.'},200);self.assertEqual(obj['status'],'approved')
 def test_employee_cannot_create_payroll_policy_or_foreign_joining(self):
  self.api.force_authenticate(self.users[2]);data={'period':'2026-02-01','policy':1,'notes':'Unauthorized payroll creation attempt.'};self.post('payroll/',data,403)
  self.assertEqual(self.api.get('/api/People/hr-foreign/workforce/joining/').status_code,404)
 def test_postgres_runtime_unscoped_and_worker_payroll_visibility(self):
  if connection.vendor!='postgresql':self.skipTest('PostgreSQL isolation check')
  run=self.make_run();self.add_entry(run)
  with transaction.atomic():
   with connection.cursor() as cursor:
    cursor.execute('SELECT current_database()');assert cursor.fetchone()[0].startswith('test_')
    cursor.execute('GRANT SELECT ON ALL TABLES IN SCHEMA public TO zentro_manufacturer_app')
    cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
   with tenant_scope(self.worker.user_id,self.factory.pk):
    self.assertEqual(PayrollEntry.objects.count(),0);self.assertEqual(Joining.objects.count(),1)
    self.assertEqual(PayrollRun.objects.filter(pk=run['id']).update(status='approved'),0)

 def test_document_upload_checksum_and_verification_gate(self):
  import io,tempfile
  from PIL import Image
  from django.core.files.uploadedfile import SimpleUploadedFile
  from django.test import override_settings
  obj=self.joining();case=Joining.objects.get(pk=obj['id']);case.checklist[0]['evidence_category']='Appointment';case.version+=1
  with tenant_scope(self.maker.user_id,self.factory.pk):case.save()
  image=io.BytesIO();Image.new('RGB',(20,20),'white').save(image,'JPEG')
  with tempfile.TemporaryDirectory() as directory,override_settings(MEDIA_ROOT=directory):
   response=self.api.post(self.root+f'joining/{case.pk}/documents/',{'version':case.version,'category':'Appointment','file':SimpleUploadedFile('appointment.jpg',image.getvalue(),content_type='image/jpeg')},format='multipart');self.assertEqual(response.status_code,201,response.data);doc=response.data
   response=self.api.get(self.root+f'documents/{doc["id"]}/download/',HTTP_ACCEPT='*/*');self.assertEqual(response.status_code,200);self.assertEqual(response['Content-Type'],'image/png');self.assertTrue(b''.join(response.streaming_content).startswith(b'\x89PNG'))
   case.refresh_from_db();self.post(f'joining/{case.pk}/',{'action':'complete','version':case.version,'reason':'Unverified required file must block completion.'},400)
   self.post(f'documents/{doc["id"]}/',{'action':'verify','version':doc['version'],'reason':'Verified appointment evidence for joining.'},200)
   case.refresh_from_db();self.post(f'joining/{case.pk}/',{'action':'complete','version':case.version,'reason':'Verified required file permits completion.'},200)
   self.api.force_authenticate(self.users[3]);self.assertEqual(self.api.get(self.root+f'documents/{doc["id"]}/download/').status_code,404)
 def test_approved_correction_closes_open_session_and_retains_punch(self):
  import uuid
  from Attendance.models import Workplace,Punch
  from Attendance.services import save_workplace
  with tenant_scope(self.maker.user_id,self.factory.pk):
   site=save_workplace(self.maker,{'name':'Test site','address':'Test address','latitude':Decimal('0'),'longitude':Decimal('0'),'radius_metres':Decimal('100'),'maximum_accuracy_metres':Decimal('20'),'active':True,'reason':'Configure isolated test GPS site.'})
  self.api.force_authenticate(self.users[2]);punch_url='/api/Attendance/hr-tests/punches/'
  def punch():return self.api.post(punch_url,{'kind':'in','workplace':site.pk,'client_request_id':str(uuid.uuid4()),'latitude':'0','longitude':'0','accuracy_metres':'10','captured_at':timezone.now().isoformat()},format='json')
  first=punch();self.assertEqual(first.status_code,201,first.data)
  arrival=timezone.now()-timedelta(seconds=1);departure=timezone.now()
  obj=self.post('corrections/',{'work_date':str(timezone.localtime(arrival).date()),'arrival':arrival.isoformat(),'departure':departure.isoformat(),'reason':'Correct forgotten clock-out after manager review.'})
  self.api.force_authenticate(self.users[3]);self.post(f'corrections/{obj["id"]}/',{'action':'approve','version':obj['version'],'reason':'Assigned manager verified corrected interval.'},200)
  self.api.force_authenticate(self.users[2]);self.assertFalse(self.api.get('/api/Attendance/hr-tests/status/').data['open'])
  sessions=self.api.get('/api/Attendance/hr-tests/sessions/').data['results'];self.assertEqual(sessions[0]['correction_id'],obj['id'])
  second=punch();self.assertEqual(second.status_code,201,second.data);self.assertNotEqual(second.data['session'],first.data['session']);self.assertEqual(Punch.objects.count(),2);self.assertTrue(self.api.get('/api/Attendance/hr-tests/status/').data['open']);self.assertEqual(punch().status_code,409)

 def test_remove_draft_entry_retains_calculation_and_requires_readd(self):
  run=self.make_run();run=self.add_entry(run);row=PayrollEntry.objects.get(run_id=run['id'])
  self.post(f'entries/{row.pk}/',{'action':'withdraw','version':row.version,'reason':'Remove mistaken employee calculation from draft.'},200)
  row.refresh_from_db();self.assertFalse(row.included);self.assertEqual(row.net,Decimal('24000.00'))
  run=PayrollRun.objects.get(pk=run['id']);self.assertEqual(self.api.get(self.root+f'entries/?run={run.pk}').data['count'],0)
  self.post(f'payroll/{run.pk}/',{'action':'submit','version':run.version,'reason':'Empty included payroll must not submit.'},400)
  updated=self.add_entry({'id':run.pk,'version':run.version});self.assertEqual(PayrollEntry.objects.count(),1);self.assertTrue(PayrollEntry.objects.get().included)

 def test_actual_runtime_employee_upload_cannot_edit_joining_checklist(self):
  if connection.vendor!='postgresql':self.skipTest('PostgreSQL isolation')
  import io,tempfile
  from PIL import Image
  from django.core.files.uploadedfile import SimpleUploadedFile
  obj=self.joining();case=Joining.objects.get(pk=obj['id']);case.checklist[0]['evidence_category']='Appointment';case.version+=1
  with tenant_scope(self.maker.user_id,self.factory.pk):case.save()
  image=io.BytesIO();Image.new('RGB',(20,20),'white').save(image,'PNG')
  with tempfile.TemporaryDirectory() as directory,override_settings(MEDIA_ROOT=directory),transaction.atomic():
   with connection.cursor() as c:
    c.execute('SELECT current_database()');assert c.fetchone()[0].startswith('test_');c.execute('GRANT SELECT ON ALL TABLES IN SCHEMA public TO zentro_manufacturer_app');c.execute('GRANT UPDATE(name) ON core_manufacturer TO zentro_manufacturer_app');c.execute('SET LOCAL ROLE zentro_manufacturer_app')
   self.api.force_authenticate(self.users[2]);response=self.api.post(self.root+f'joining/{case.pk}/documents/',{'version':case.version,'category':'Appointment','file':SimpleUploadedFile('appointment.png',image.getvalue(),content_type='image/png')},format='multipart');self.assertEqual(response.status_code,201,response.data)
   with tenant_scope(self.worker.user_id,self.factory.pk):
    current=Joining.objects.get(pk=case.pk);self.assertEqual(current.version,case.version+1)
    with self.assertRaises(DatabaseError),transaction.atomic():Joining.objects.filter(pk=case.pk).update(notes='Employee may not edit administrator checklist',version=current.version+1)
