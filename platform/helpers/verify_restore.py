"""Local-only, non-destructive database/media restore rehearsal.
Only a uniquely named scratch database created by this invocation may be dropped.
"""
import os,sys,json,hashlib,re,subprocess,zipfile
from pathlib import Path
from datetime import datetime
import uuid
import psycopg2
from psycopg2 import sql
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','manufacturer_erp.maintenance_settings')
import django;django.setup()
from django.conf import settings
from django.apps import apps
from manufacturer_erp.backup_model_state import applied_file_columns
from manufacturer_erp.backup_clients import postgres_clients

BASE=Path(__file__).resolve().parent.parent
from manufacturer_erp.backup_paths import private_backup_root
folder=private_backup_root(BASE)/('restore_rehearsal_'+datetime.now().strftime('%Y%m%d_%H%M%S'))
folder.mkdir()
config=settings.DATABASES['default']
if config['ENGINE']!='django.db.backends.postgresql' or config['HOST'] not in ['127.0.0.1','localhost','::1']:
 raise RuntimeError('Restore rehearsal is restricted to the configured local PostgreSQL instance.')
params={'host':config['HOST'],'port':config['PORT'],'user':config['USER'],'password':config['PASSWORD']}
target='zentro_restore_verify_'+uuid.uuid4().hex[:12]
assert re.fullmatch(r'zentro_restore_verify_[0-9a-f]{12}',target) and target!=config['NAME']
result={'status':'in_progress','scratch_database':target,'scratch_database_removed':False,'media_scope':'Current platform MEDIA_ROOT and active installed-model file references only; legacy external media is not validated.'}
admin=source=restored=None;created_oid=None

from manufacturer_erp.backup_schema import comparable

def hash_rows(cursor,table):
 cursor.execute(sql.SQL("SELECT row_to_json(t)::text FROM public.{} t ORDER BY convert_to(row_to_json(t)::text,'UTF8')").format(sql.Identifier(table)))
 digest=hashlib.sha256();count=0
 while True:
  rows=cursor.fetchmany(500)
  if not rows:break
  for (value,) in rows:digest.update(value.encode('utf-8')+b'\n');count+=1
 return {'rows':count,'sha256':digest.hexdigest()}

def inventory(conn):
 with conn.cursor() as c:
  c.execute("SET TIME ZONE 'UTC'");c.execute("SET datestyle TO ISO,YMD")
  c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")
  names=[r[0] for r in c.fetchall()]
  rows={name:hash_rows(c,name) for name in names}
  c.execute("SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class JOIN pg_namespace n ON n.oid=relnamespace WHERE n.nspname='public' AND relkind='r' ORDER BY relname")
  policies=c.fetchall()
  c.execute("SELECT table_name,column_name,data_type,is_nullable,column_default FROM information_schema.columns WHERE table_schema='public' ORDER BY table_name,ordinal_position")
  columns=c.fetchall()
  c.execute("SELECT t.relname,k.conname,pg_get_constraintdef(k.oid) FROM pg_constraint k JOIN pg_class t ON t.oid=k.conrelid JOIN pg_namespace n ON n.oid=t.relnamespace WHERE n.nspname='public' ORDER BY t.relname,k.conname")
  constraints=c.fetchall()
  c.execute("SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY tablename,indexname")
  indexes=c.fetchall()
  c.execute("SELECT c.relname,t.tgname,pg_get_triggerdef(t.oid) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND NOT t.tgisinternal ORDER BY c.relname,t.tgname")
  triggers=c.fetchall()
  c.execute("SELECT p.proname,pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' AND p.prokind IN ('f','p') ORDER BY p.proname,p.oid")
  functions=c.fetchall()
  c.execute("SELECT tablename,policyname,permissive,roles,cmd,qual,with_check FROM pg_policies WHERE schemaname='public' ORDER BY tablename,policyname")
  rules=c.fetchall()
  c.execute("SELECT c.relname,has_table_privilege('zentro_manufacturer_app',c.oid,'SELECT'),has_table_privilege('zentro_manufacturer_app',c.oid,'INSERT'),has_table_privilege('zentro_manufacturer_app',c.oid,'UPDATE'),has_table_privilege('zentro_manufacturer_app',c.oid,'DELETE'),has_table_privilege('zentro_manufacturer_app',c.oid,'TRUNCATE') FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind='r' ORDER BY c.relname")
  table_privileges=c.fetchall()
  c.execute("SELECT c.relname,a.attname,has_column_privilege('zentro_manufacturer_app',c.oid,a.attname,'SELECT'),has_column_privilege('zentro_manufacturer_app',c.oid,a.attname,'INSERT'),has_column_privilege('zentro_manufacturer_app',c.oid,a.attname,'UPDATE') FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_attribute a ON a.attrelid=c.oid WHERE n.nspname='public' AND c.relkind='r' AND a.attnum>0 AND NOT a.attisdropped ORDER BY c.relname,a.attnum")
  column_privileges=c.fetchall()
  c.execute("SELECT p.proname,pg_get_function_identity_arguments(p.oid),p.proowner::regrole::text,p.prosecdef,p.proconfig,has_function_privilege('zentro_manufacturer_app',p.oid,'EXECUTE') FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public' AND p.prokind IN ('f','p') ORDER BY p.proname,pg_get_function_identity_arguments(p.oid)")
  function_privileges=c.fetchall()
 return {'tables':rows,'schema':{'rls':policies,'columns':columns,'constraints':constraints,'indexes':indexes,'triggers':triggers,'functions':functions,'policies':rules,'table_privileges':table_privileges,'column_privileges':column_privileges,'function_privileges':function_privileges}}

def media_inventory(root):
 files={}
 if not root.exists():return files
 for file in root.rglob('*'):
  if not file.is_file():continue
  if file.is_symlink() or not file.resolve().is_relative_to(root):raise RuntimeError('A media path leaves the configured media root; no external file copied.')
  files[file.relative_to(root).as_posix()]=hashlib.sha256(file.read_bytes()).hexdigest()
 return files

def code_inventory():
 files={};excluded={'venv','.venv','runtimes','backups','media','__pycache__','.git','.pytest_cache','node_modules'}
 for directory,dirs,names in os.walk(BASE,followlinks=False):
  current=Path(directory)
  dirs[:]=[name for name in dirs if name.lower() not in excluded and not name.lower().startswith('.venv-') and not (current/name/'pyvenv.cfg').is_file() and not (current/name).is_symlink() and (current/name).resolve().is_relative_to(BASE)]
  for name in names:
   file=current/name
   if name.startswith('.env') or file.suffix.lower() in ['.pyc','.sqlite3','.db','.dump','.log','.tmp','.pem','.key','.p12','.pfx']:continue
   if file.is_symlink() or not file.resolve().is_relative_to(BASE):raise RuntimeError('Code path leaves the application root.')
   files[file.relative_to(BASE).as_posix()]=hashlib.sha256(file.read_bytes()).hexdigest()
 return files

def command(args,key,overrides=None,cwd=None):
 environment=os.environ.copy();environment['PGPASSWORD']=config['PASSWORD']
 if overrides:environment.update(overrides)
 execution=subprocess.run(args,env=environment,capture_output=True,cwd=cwd)
 if execution.returncode:
  (folder/(key+'-private-diagnostics.txt')).write_bytes(execution.stderr)
  raise RuntimeError(key+' failed; private diagnostics retained in backup folder.')
 return execution.stdout

try:
 root=Path(settings.MEDIA_ROOT).resolve();media_before=media_inventory(root)
 code_before=code_inventory()
 source=psycopg2.connect(dbname=config['NAME'],**params)
 tools=postgres_clients(source.server_version,os.environ.get('PG_BIN_DIR'))
 result['postgres_client_major']=source.server_version//10000
 source.set_session(isolation_level='REPEATABLE READ',readonly=True)
 expected=inventory(source)
 with source.cursor() as c:
  c.execute('SELECT pg_export_snapshot()');snapshot=c.fetchone()[0]
  c.execute("SELECT pg_encoding_to_char(encoding),datcollate,datctype,datlocprovider FROM pg_database WHERE datname=current_database()")
  encoding,collate,ctype,provider=c.fetchone()
  if provider!='c':raise RuntimeError('This rehearsal requires an explicit reviewed create-database configuration for non-libc locale providers.')
  refs=[]
  c.execute('SELECT app,name FROM public.django_migrations')
  file_columns,pending_migrations=applied_file_columns(c.fetchall())
  result['file_reference_model_state']='Applied migrations; pending source schema is not assumed to exist.'
  result['pending_source_migrations']=[list(node) for node in pending_migrations]
  for table,column in file_columns:
   c.execute(sql.SQL("SELECT {} FROM public.{} WHERE {} IS NOT NULL AND {}<>''").format(sql.Identifier(column),sql.Identifier(table),sql.Identifier(column),sql.Identifier(column)))
   refs.extend(value.replace('\\','/') for (value,) in c.fetchall())
 archive=folder/'database.dump'
 common=['-h',str(config['HOST']),'-p',str(config['PORT']),'-U',str(config['USER'])]
 command([str(tools['pg_dump']),*common,'-Fc','--snapshot='+snapshot,'-f',str(archive),config['NAME']],'dump')
 command([str(tools['pg_restore']),'--list',str(archive)],'archive-list')
 source.rollback();source.close();source=None
 with zipfile.ZipFile(folder/'media.zip','w',compression=zipfile.ZIP_DEFLATED) as output:
  for relative in sorted(media_before):output.write(root/relative,relative)
 media_after=media_inventory(root)
 if media_before!=media_after:raise RuntimeError('Media changed during the rehearsal; take a quiesced matching backup before treating it as verified.')
 restored_media=(folder/'media_restored').resolve();restored_media.mkdir()
 with zipfile.ZipFile(folder/'media.zip') as archive_media:
  for item in archive_media.infolist():
   destination=(restored_media/item.filename).resolve()
   if not destination.is_relative_to(restored_media):raise RuntimeError('Unsafe media archive entry rejected.')
   destination.parent.mkdir(parents=True,exist_ok=True)
   with archive_media.open(item) as content:destination.write_bytes(content.read())
 if media_inventory(restored_media)!=media_before:raise RuntimeError('Restored media hash mismatch.')
 missing=[name for name in refs if name not in media_before]
 if missing:raise RuntimeError('An active uploaded-file reference is absent from the configured media root; complete media coverage is not verified.')
 with zipfile.ZipFile(folder/'application.zip','w',compression=zipfile.ZIP_DEFLATED) as code_archive:
  for relative in sorted(code_before):code_archive.write(BASE/relative,relative)
 if code_inventory()!=code_before:raise RuntimeError('Application source changed during backup; repeat with a stable release.')
 restored_code=(folder/'application_restored').resolve();restored_code.mkdir()
 with zipfile.ZipFile(folder/'application.zip') as code_archive:
  for entry in code_archive.infolist():
   destination=(restored_code/entry.filename).resolve()
   if not destination.is_relative_to(restored_code):raise RuntimeError('Unsafe application archive entry rejected.')
   destination.parent.mkdir(parents=True,exist_ok=True)
   with code_archive.open(entry) as content:destination.write_bytes(content.read())
 for relative,digest in code_before.items():
  if hashlib.sha256((restored_code/relative).read_bytes()).hexdigest()!=digest:raise RuntimeError('Restored application source hash mismatch.')
 admin=psycopg2.connect(dbname='postgres',**params);admin.autocommit=True
 with admin.cursor() as c:
  c.execute('SELECT 1 FROM pg_database WHERE datname=%s',[target]);assert c.fetchone() is None
  c.execute(sql.SQL('CREATE DATABASE {} WITH TEMPLATE template0 ENCODING {} LC_COLLATE {} LC_CTYPE {}').format(sql.Identifier(target),sql.Literal(encoding),sql.Literal(collate),sql.Literal(ctype)))
  c.execute('SELECT oid FROM pg_database WHERE datname=%s',[target]);created_oid=c.fetchone()[0]
  c.execute(sql.SQL('REVOKE CONNECT ON DATABASE {} FROM PUBLIC').format(sql.Identifier(target)))
 command([str(tools['pg_restore']),*common,'--exit-on-error','-d',target,str(archive)],'restore')
 restored=psycopg2.connect(dbname=target,**params);restored.autocommit=True
 actual=inventory(restored)
 if comparable(expected)!=comparable(actual):
  result['mismatched_tables']=[name for name in set(expected['tables'])|set(actual['tables']) if expected['tables'].get(name)!=actual['tables'].get(name)]
  result['schema_mismatches']=[key for key in expected['schema'] if expected['schema'][key]!=actual['schema'][key]]
  (folder/'private-schema-comparison.json').write_text(json.dumps({'expected':expected['schema'],'actual':actual['schema']},default=str),encoding='utf-8')
  raise RuntimeError('Restored table digests or schema security objects differ from the source snapshot.')
 # Identity/serial counters may legitimately be ahead after rolled-back work,
 # but the next active-model ID must not collide with restored rows.
 active_tables={model._meta.db_table for model in apps.get_models(include_auto_created=True)}
 sequence_count=0
 with restored.cursor() as c:
  c.execute("SELECT s.relname,t.relname,a.attname FROM pg_class s JOIN pg_depend d ON d.objid=s.oid JOIN pg_class t ON t.oid=d.refobjid JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=d.refobjsubid JOIN pg_namespace n ON n.oid=t.relnamespace WHERE s.relkind='S' AND d.deptype IN ('a','i') AND n.nspname='public'")
  owned_sequences=c.fetchall()
  for sequence,table,column in owned_sequences:
   if table not in active_tables:continue
   c.execute(sql.SQL('SELECT last_value,is_called FROM public.{}').format(sql.Identifier(sequence)))
   last,called=c.fetchone()
   c.execute('SELECT seqincrement,seqcycle,seqmax FROM pg_sequence WHERE seqrelid=%s::regclass',['public.'+sql.Identifier(sequence).as_string(restored)])
   increment,cycles,maximum_value=c.fetchone()
   if increment<=0 or cycles:raise RuntimeError('An active-model sequence needs explicit review for nonpositive increments or cycling.')
   c.execute(sql.SQL('SELECT max({}) FROM public.{}').format(sql.Identifier(column),sql.Identifier(table)))
   maximum=c.fetchone()[0]
   next_value=last+(increment if called else 0)
   if next_value>maximum_value or (maximum is not None and next_value<=maximum):raise RuntimeError('A restored active-model sequence would reuse an existing row identifier or exceed its range.')
   sequence_count+=1
 with restored.cursor() as c:
  c.execute("SELECT m.user_id,m.manufacturer_id FROM core_membership m JOIN auth_user u ON u.id=m.user_id JOIN core_manufacturer f ON f.id=m.manufacturer_id WHERE m.active AND m.role='admin' AND u.is_active AND f.active ORDER BY m.id LIMIT 1")
  active_member=c.fetchone()
  c.execute('SET ROLE zentro_manufacturer_app')
  c.execute('SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user');assert c.fetchone()==(False,False)
  for key in ['zentro.user_id','zentro.manufacturer_id','zentro.notification_worker','zentro.auth_operation']:
   c.execute('SELECT set_config(%s,%s,false)',[key,''])
  protected=[name for name,enabled,forced in expected['schema']['rls'] if enabled and forced]
  for table in protected:
   c.execute(sql.SQL('SELECT count(*) FROM public.{}').format(sql.Identifier(table)))
   if c.fetchone()[0]!=0:raise RuntimeError('Restored runtime role sees protected rows without authenticated tenant context.')
  positive_probe='not_available'
  if active_member:
   user_id,tenant_id=active_member
   c.execute("SELECT set_config('zentro.user_id',%s,false),set_config('zentro.manufacturer_id',%s,false),set_config('zentro.local_pilot','on',false)",[str(user_id),str(tenant_id)])
   c.execute('SELECT public.zentro_can_access(%s,true)',[tenant_id])
   if c.fetchone()[0]:
    c.execute('SELECT count(*) FROM "People_profile" WHERE manufacturer_id=%s',[tenant_id])
    if c.fetchone()[0]<1:raise RuntimeError('Restored assigned administrator cannot read their expected tenant work profile.')
    positive_probe='assigned_admin_profile_read_passed'
   else:positive_probe='existing_access_policy_blocks_account'
  c.execute('RESET ROLE')
 # Exercise the recovered source with the recovered DB/media, never source data.
 app_probe=r'''
import os,hashlib,io
from pathlib import Path
from django.conf import settings
settings.MEDIA_ROOT=Path(os.environ['RESTORE_MEDIA_ROOT'])
import django;django.setup()
from django.core.management import call_command
from django.db import connection,transaction
from core.models import Membership
from core.jwt import issue_token
from rest_framework.test import APIClient
from django.contrib.staticfiles import finders
import core.models,ManufacturingReports.views,Frontend_Reports.views,Accounting.journals,Frontend_Accounting.views
assert Path(settings.BASE_DIR).resolve()==Path.cwd().resolve()
assert all(Path(module.__file__).resolve().is_relative_to(Path.cwd().resolve()) for module in [core.models,ManufacturingReports.views,Frontend_Reports.views,Accounting.journals,Frontend_Accounting.views])
assert connection.settings_dict['NAME']==os.environ['RESTORE_EXPECTED_DB']
with connection.cursor() as c:
 c.execute('SELECT current_database()');assert c.fetchone()[0]==os.environ['RESTORE_EXPECTED_DB']
call_command('check',verbosity=0)
def probe_media_hashes():
 return {str(path.relative_to(settings.MEDIA_ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in settings.MEDIA_ROOT.rglob('*') if path.is_file()}
original_probe_media=probe_media_hashes();probe_files=[]
with transaction.atomic():
 member=Membership.objects.filter(active=True,role='admin',user__is_active=True,manufacturer__active=True).select_related('user','manufacturer').first()
 assert member is not None
 token=issue_token(member.user)
 api=APIClient();api.credentials(HTTP_AUTHORIZATION='Bearer '+token);api.cookies[settings.JWT_COOKIE_NAME]=token
 with connection.cursor() as c:c.execute('SET LOCAL ROLE zentro_manufacturer_app')
 assert api.get('/api/workspace/context/').status_code==200
 for kind in ['stock','ledger','wip','shipping']:
  assert api.get(f'/api/Reports/{member.manufacturer.slug}/{kind}/').status_code==200
 exported=api.post(f'/api/Reports/{member.manufacturer.slug}/stock/export/',{},format='json');assert exported.status_code==200
 page=api.get('/reports/');assert page.status_code==200
 assert b'platform/reports.js' in b''.join(page.streaming_content)
 assert Path(finders.find('platform/reports.js')).resolve().is_relative_to(Path.cwd().resolve())
 if 'Accounting_journal' in connection.introspection.table_names():
  import uuid
  prefix='/api/Accounting/'+member.manufacturer.slug+'/'
  def saved(path,values):
   response=api.post(prefix+path,values,format='json');assert response.status_code==201;return response.data
  reason='Synthetic recovered-source acceptance fixture, rolled back'
  book=saved('books/',{'code':'RECOVERY-'+uuid.uuid4().hex[:8],'name':'Synthetic recovery book','active':True,'reason':reason})
  year=saved('years/',{'book_id':book['id'],'starts_on':'2026-04-01','ends_on':'2027-03-31','closed':False,'active':True,'reason':reason})
  accounts=[saved('accounts/',{'book_id':book['id'],'code':code,'name':'Synthetic recovery '+code,'account_type':kind,'posting_allowed':True,'active':True,'reason':reason}) for code,kind in [('DEBIT','asset'),('CREDIT','liability')]]
  values={'book_id':book['id'],'financial_year_id':year['id'],'reference':'RECOVERY-DRAFT','entry_date':'2026-05-01','narration':'Synthetic recovered-source journal acceptance, never posted','reason':reason,'client_request_id':str(uuid.uuid4()),'lines':[{'account':accounts[0]['id'],'debit':'10.25'},{'account':accounts[1]['id'],'credit':'10.25'}]}
  draft=saved('journals/',values)
  retry=api.post(prefix+'journals/',values,format='json');assert retry.status_code==200 and retry.data['replayed'] and retry.data['id']==draft['id']
  edited=api.patch(prefix+f"journals/{draft['id']}/",{**values,'version':0,'client_request_id':str(uuid.uuid4()),'narration':'Revised synthetic recovered-source journal, never posted'},format='json')
  assert edited.status_code==200 and edited.data['version']==1 and edited.data['debit_total']=='10.25'
  history=api.get(prefix+f"journals/{draft['id']}/history/");assert history.status_code==200 and history.data['count']==2
  assert history.data['results'][1]['snapshot']['narration']==values['narration']
  revision=api.get(prefix+f"journals/{draft['id']}/revisions/0/")
  assert revision.status_code==200 and revision.data['snapshot']['narration']==values['narration'] and revision.data['current_version']==1
  assert revision['Cache-Control']=='private, no-store'
  print_page=api.get(f"/journal-print/?manufacturer={member.manufacturer.slug}&journal={draft['id']}&version=0")
  assert print_page.status_code==200 and b'platform/journal-print.js' in b''.join(print_page.streaming_content)
  assert Path(finders.find('platform/journal-print.js')).resolve().is_relative_to(Path.cwd().resolve())
  if 'Accounting_evidence' in connection.introspection.table_names():
   from PIL import Image
   from django.core.files.uploadedfile import SimpleUploadedFile
   from Accounting.models import Evidence
   from core.tenancy import tenant_scope
   output=io.BytesIO();Image.new('RGB',(8,8),'blue').save(output,format='PNG');image_bytes=output.getvalue()
   upload_id=str(uuid.uuid4());evidence_url=prefix+f"journals/{draft['id']}/evidence/"
   def evidence_values():
    return {'journal_version':1,'reference':'RECOVERY-SUPPORT','revision':'A','title':'Synthetic recovered evidence','reason':reason,'client_request_id':upload_id,'file':SimpleUploadedFile('recovery.png',image_bytes,content_type='image/png')}
   uploaded=api.post(evidence_url,evidence_values(),format='multipart');assert uploaded.status_code==201
   document=uploaded.data['document']
   retry=api.post(evidence_url,evidence_values(),format='multipart');assert retry.status_code==200 and retry.data['replayed'] and retry.data['document']['id']==document['id']
   download=api.get(evidence_url+str(document['id'])+'/download/');assert download.status_code==200
   assert hashlib.sha256(b''.join(download.streaming_content)).hexdigest()==document['sha256']
   withdrawn=api.post(evidence_url+str(document['id'])+'/withdraw/',{'journal_version':1,'reason':'Synthetic recovery withdrawal retaining evidence','client_request_id':str(uuid.uuid4())},format='json')
   assert withdrawn.status_code==200 and withdrawn.data['document']['withdrawn']
   download=api.get(evidence_url+str(document['id'])+'/download/');assert download.status_code==200
   assert hashlib.sha256(b''.join(download.streaming_content)).hexdigest()==document['sha256']
   with tenant_scope(member.user_id,member.manufacturer_id):
    stored_name=Evidence.objects.get(pk=document['id']).file.name
   assert stored_name not in original_probe_media and stored_name.startswith('accounting_evidence/')
   probe_files.append(stored_name)
  if 'Accounting_journalreview' in connection.introspection.table_names():
   policy=api.post(prefix+f"review-policies/{book['id']}/",{'active':True,'mode':'any','allow_contributors':True,
    'reviewer_memberships':[member.pk],'reason':reason},format='json');assert policy.status_code==200
   submitted={'journal_version':1,'reason':reason,'client_request_id':str(uuid.uuid4())}
   reviewed=api.post(prefix+f"journals/{draft['id']}/review/",submitted,format='json');assert reviewed.status_code==201
   review=reviewed.data
   repeated=api.post(prefix+f"journals/{draft['id']}/review/",submitted,format='json');assert repeated.status_code==200 and repeated.data['replayed']
   approved=api.post(prefix+f"reviews/{review['id']}/actions/",{'version':0,'action':'approve','reason':reason,'client_request_id':str(uuid.uuid4())},format='json')
   assert approved.status_code==200 and approved.data['status']=='approved'
   locked=api.get(prefix+f"journals/{draft['id']}/");assert locked.status_code==200 and locked.data['review_lock']['id']==review['id']
   withdrawn=api.post(prefix+f"reviews/{review['id']}/actions/",{'version':1,'action':'withdraw','reason':reason,'client_request_id':str(uuid.uuid4())},format='json')
   assert withdrawn.status_code==200 and withdrawn.data['status']=='withdrawn'
   assert api.get(prefix+f"reviews/{review['id']}/history/").data['count']==3
   review_page=api.get('/accounting-reviews/');assert review_page.status_code==200 and b'platform/reviews.js' in b''.join(review_page.streaming_content)
   assert Path(finders.find('platform/reviews.js')).resolve().is_relative_to(Path.cwd().resolve())
   if 'Accounting_ledgerentry' in connection.introspection.table_names():
    # Application posting is disabled. Only the scratch maintenance connection
    # seeds immutable facts, then reports are read through actual JWT/runtime RLS.
    from Accounting.models import LedgerEntry,LedgerLine,JournalReview,Account
    from Accounting.reviews import review_snapshot
    from core.tenancy import tenant_scope
    revised=api.patch(prefix+f"journals/{draft['id']}/",{**values,'version':1,'client_request_id':str(uuid.uuid4()),
      'narration':'Synthetic immutable ledger report recovery source'},format='json');assert revised.status_code==200
    reviewed=api.post(prefix+f"journals/{draft['id']}/review/",{'journal_version':2,'reason':reason,'client_request_id':str(uuid.uuid4())},format='json')
    assert reviewed.status_code==201
    rid=reviewed.data['id']
    approved=api.post(prefix+f"reviews/{rid}/actions/",{'version':0,'action':'approve','reason':reason,'client_request_id':str(uuid.uuid4())},format='json')
    assert approved.status_code==200
    with tenant_scope(member.user_id,member.manufacturer_id):
     with connection.cursor() as c:c.execute('RESET ROLE')
     frozen=review_snapshot(JournalReview.objects.get(pk=rid));source=frozen['source_snapshot']['journal']
     entry=LedgerEntry.objects.create(manufacturer=member.manufacturer,book_id=book['id'],financial_year_id=year['id'],
       source_review_id=rid,source_review_version=frozen['version'],review_snapshot=frozen,entry_date=source['entry_date'],
       reference=source['reference'],narration=source['narration'],debit_total=source['debit_total'],credit_total=source['credit_total'],
       actor=member.user,reason=reason,client_request_id=uuid.uuid4(),request_hash='a'*64)
     for line in source['lines']:
      LedgerLine.objects.create(manufacturer=member.manufacturer,book_id=book['id'],entry=entry,
        account_type=Account.objects.get(pk=line['account_id']).account_type,**line)
     with connection.cursor() as c:c.execute('SET LOCAL ROLE zentro_manufacturer_app')
    filters={'book':book['id'],'date_from':'2026-04-01','date_to':'2027-03-31'}
    registered=api.get(prefix+'ledger/entries/',filters);assert registered.status_code==200 and registered.data['count']==1
    statement=api.get(prefix+'ledger/statement/',{**filters,'account':accounts[0]['id']})
    assert statement.status_code==200 and statement.data['totals']['closing']=='10.25'
    trial=api.get(prefix+'ledger/trial-balance/',filters);assert trial.status_code==200 and trial.data['totals']['balanced']
    assert api.get(prefix+f"ledger/entries/{entry.pk}/").data['lines']['count']==2
    ledger_page=api.get('/financial-ledger/');assert ledger_page.status_code==200 and b'platform/ledger.js' in b''.join(ledger_page.streaming_content)
    assert Path(finders.find('platform/ledger.js')).resolve().is_relative_to(Path.cwd().resolve())
  journal_page=api.get('/journals/');assert journal_page.status_code==200 and b'platform/journals.js' in b''.join(journal_page.streaming_content)
  assert Path(finders.find('platform/journals.js')).resolve().is_relative_to(Path.cwd().resolve())
  from core.tenancy import tenant_scope
  with tenant_scope(member.user_id,member.manufacturer_id):
   with connection.cursor() as c:c.execute('SET CONSTRAINTS ALL IMMEDIATE');c.execute('SET CONSTRAINTS ALL DEFERRED')
 if member.manufacturer.logo:
  logo=api.get(f'/branding/{member.manufacturer.slug}/logo/');assert logo.status_code==200
  served=b''.join(logo.streaming_content)
  assert served==(settings.MEDIA_ROOT/member.manufacturer.logo.name).read_bytes()
 with connection.cursor() as c:c.execute('RESET ROLE')
 transaction.set_rollback(True)
for relative in probe_files:
 path=(settings.MEDIA_ROOT/relative).resolve()
 assert path.is_relative_to(settings.MEDIA_ROOT.resolve()) and relative not in original_probe_media
 path.unlink()
assert probe_media_hashes()==original_probe_media
connection.close()
print('Restored source, JWT/context, reports/export, available journal and protected-evidence lifecycles, frontend/static and configured logo passed; fixture rows rolled back, only newly generated probe files removed, original media preserved.')
'''
 command([sys.executable,'-c',app_probe],'restored-application',overrides={
  'DATABASE_NAME':target,'DATABASE_HOST':str(config['HOST']),'DATABASE_PORT':str(config['PORT']),
  'DATABASE_USER':str(config['USER']),'DATABASE_PASSWORD':str(config['PASSWORD']),
  'DJANGO_SETTINGS_MODULE':'manufacturer_erp.settings','DJANGO_DEBUG':'1',
  'PYTHONPATH':os.pathsep.join(str(restored_code/path) for path in ['','backend','frontend']),
  'DJANGO_SECRET_KEY':settings.SECRET_KEY,'DJANGO_ALLOWED_HOSTS':'testserver,localhost,127.0.0.1',
  'EMAIL_BACKEND':'django.core.mail.backends.locmem.EmailBackend','NOTIFICATION_EMAIL_ENABLED':'0','IDENTITY_EMAIL_ENABLED':'0',
  'RESTORE_EXPECTED_DB':target,'RESTORE_MEDIA_ROOT':str(restored_media)},cwd=restored_code)
 if inventory(restored)['tables']!=expected['tables']:raise RuntimeError('Restored application smoke left unexpected database row changes.')
 result.update(status='verified',schema_comparison='Exact except equivalent literal-only varchar-array to text-array cast notation',table_count=len(expected['tables']),row_count=sum(v['rows'] for v in expected['tables'].values()),forced_rls_tables=len(protected),active_sequences_checked=sequence_count,positive_runtime_probe=positive_probe,restored_application_probe='passed',restored_journal_probe='passed' if 'Accounting_journal' in expected['tables'] else 'not_available',restored_revision_print_probe='passed' if 'Accounting_journal' in expected['tables'] else 'not_available',restored_evidence_probe='passed' if 'Accounting_evidence' in expected['tables'] else 'not_available',restored_review_probe='passed' if 'Accounting_journalreview' in expected['tables'] else 'not_available',restored_financial_reports_probe='passed' if 'Accounting_ledgerentry' in expected['tables'] else 'not_available',source_files=len(code_before),source_archive_bytes=(folder/'application.zip').stat().st_size,media_files=len(media_before),active_file_references=len(refs),archive_bytes=archive.stat().st_size,tables=expected['tables'],media_hashes=media_before,source_hashes=code_before)
except Exception as error:
 result.update(status='failed',error_type=type(error).__name__)
 (folder/'private-diagnostics.txt').write_text(str(error),encoding='utf-8')
finally:
 for conn in [source,restored]:
  if conn is not None:conn.close()
 if created_oid is not None:
  try:
   assert admin is not None and re.fullmatch(r'zentro_restore_verify_[0-9a-f]{12}',target) and target!=config['NAME']
   with admin.cursor() as c:
    c.execute('SELECT oid FROM pg_database WHERE datname=%s',[target]);found=c.fetchone()
    if found!=(created_oid,):raise RuntimeError('Scratch database identity changed; refusing cleanup.')
    c.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(target)))
    c.execute('SELECT 1 FROM pg_database WHERE datname=%s',[target]);result['scratch_database_removed']=c.fetchone() is None
  except Exception as error:
   result['cleanup_error_type']=type(error).__name__;result['status']='failed'
 if admin is not None:admin.close()
 (folder/'verification.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
print('Restore rehearsal:',result['status'],'; scratch removed:',result['scratch_database_removed'],'; report:',folder/'verification.json')
if result['status']!='verified':sys.exit(1)
print('Verified table/row/forced-RLS/media counts:',result['table_count'],result['row_count'],result['forced_rls_tables'],result['media_files'])
