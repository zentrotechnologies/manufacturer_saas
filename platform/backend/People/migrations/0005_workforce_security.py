from django.db import migrations

TABLES=['joining','joiningfile','attendancecorrection','payrollpolicy','payrollrun','payrollentry','hrevent']
def enable(apps,editor):
 if editor.connection.vendor!='postgresql':return
 sql=editor.execute
 sql("""CREATE FUNCTION public.zentro_hr_own(t bigint,e bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$ SELECT public.zentro_can_access(t) AND EXISTS(SELECT 1 FROM core_membership m WHERE m.id=e AND m.manufacturer_id=t AND m.active AND m.user_id::text=current_setting('zentro.user_id',true)) $$""")
 sql("""CREATE FUNCTION public.zentro_hr_manager(t bigint,e bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$ SELECT public.zentro_can_access(t) AND EXISTS(SELECT 1 FROM public."People_reportingline" r JOIN public."People_profile" p ON p.id=r.employee_id JOIN core_membership m ON m.id=r.manager_id WHERE r.manufacturer_id=t AND p.membership_id=e AND r.active AND m.active AND m.user_id::text=current_setting('zentro.user_id',true) AND m.id<>e) $$""")
 for name in ['joining','payrollrun','payrollpolicy']:
  if name=='payrollpolicy':sql('ALTER TABLE "People_payrollpolicy" ADD CONSTRAINT hr_policy_tenant UNIQUE(id,manufacturer_id)')
 for name,column,parent in [('joining','employee','core_membership'),('attendancecorrection','employee','core_membership'),('payrollentry','employee','core_membership'),('joiningfile','joining','People_joining'),('payrollentry','run','People_payrollrun'),('payrollrun','policy','People_payrollpolicy')]:
  sql(f'ALTER TABLE "People_{name}" ADD CONSTRAINT hr_{name}_{column}_tenant FOREIGN KEY({column}_id,manufacturer_id) REFERENCES "{parent}"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
 sql("""CREATE FUNCTION public.zentro_hr_payslip(t bigint,r bigint,e bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$ SELECT public.zentro_hr_own(t,e) AND EXISTS(SELECT 1 FROM public."People_payrollrun" p WHERE p.id=r AND p.manufacturer_id=t AND p.status='approved') $$""")
 for name in TABLES:
  table='People_'+name;admin='public.zentro_can_access(manufacturer_id,true)'
  own='public.zentro_hr_own(manufacturer_id,employee_id)'
  read=admin;write=admin
  if name=='joining':read=f'({admin} OR {own})'
  if name=='attendancecorrection':read=f'({admin} OR {own} OR public.zentro_hr_manager(manufacturer_id,employee_id))';write=f'({own} OR public.zentro_hr_manager(manufacturer_id,employee_id))'
  if name=='joiningfile':
   owner='EXISTS(SELECT 1 FROM "People_joining" j WHERE j.id=joining_id AND j.manufacturer_id=manufacturer_id AND public.zentro_hr_own(j.manufacturer_id,j.employee_id))'
   read=f'({admin} OR {owner})';write=read
  if name=='payrollentry':read=f'({admin} OR public.zentro_hr_payslip(manufacturer_id,run_id,employee_id))'
  if name=='hrevent':write=admin+' OR public.zentro_can_access(manufacturer_id)'
  sql(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
  sql(f'CREATE POLICY hr_{name}_read ON "{table}" FOR SELECT USING ({read})')
  sql(f'CREATE POLICY hr_{name}_insert ON "{table}" FOR INSERT WITH CHECK ({write})')
  if name not in ['hrevent','payrollpolicy']:sql(f'CREATE POLICY hr_{name}_update ON "{table}" FOR UPDATE USING ({write}) WITH CHECK ({write})')
 sql("""CREATE FUNCTION public.zentro_hr_guard() RETURNS trigger LANGUAGE plpgsql AS $$
 DECLARE r public."People_payrollrun"; j public."People_joining"; p public."People_payrollpolicy"; component jsonb; extra numeric=0; deduction numeric=0; expected numeric; BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'HR records are retained'; END IF;
 IF NOT public.zentro_can_access(NEW.manufacturer_id) THEN RAISE EXCEPTION 'Scoped active manufacturer required'; END IF;
 IF TG_TABLE_NAME='People_hrevent' THEN
   IF TG_OP<>'INSERT' OR NEW.actor_id::text<>current_setting('zentro.user_id',true) THEN RAISE EXCEPTION 'Immutable actor-bound HR history required'; END IF;
   RETURN NEW;
 END IF;
 IF TG_OP='INSERT' THEN
   IF NEW.created_by_id::text<>current_setting('zentro.user_id',true) THEN RAISE EXCEPTION 'Actor-bound creation required'; END IF;
 ELSE
   IF NEW.manufacturer_id<>OLD.manufacturer_id OR NEW.created_by_id<>OLD.created_by_id OR NEW.created_at<>OLD.created_at OR NEW.version<>OLD.version+1 THEN RAISE EXCEPTION 'HR identity/version is immutable'; END IF;
 END IF;
 IF TG_TABLE_NAME='People_payrollpolicy' AND TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Payroll policies are immutable; create a new policy'; END IF;
 IF TG_TABLE_NAME='People_joining' THEN
   IF TG_OP='UPDATE' AND (OLD.status='completed' OR NEW.employee_id<>OLD.employee_id) THEN RAISE EXCEPTION 'Completed joining is frozen'; END IF;
   IF NEW.status='completed' AND (NEW.completed_by_id::text<>current_setting('zentro.user_id',true) OR NOT public.zentro_can_access(NEW.manufacturer_id,true) OR jsonb_array_length(NEW.checklist)=0 OR EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.checklist) x WHERE (x->>'required')::boolean AND NOT (x->>'completed')::boolean)) THEN RAISE EXCEPTION 'Required joining checks must be completed by an administrator'; END IF;
 ELSIF TG_TABLE_NAME='People_joiningfile' THEN
   SELECT * INTO j FROM public."People_joining" WHERE id=NEW.joining_id AND manufacturer_id=NEW.manufacturer_id;
   IF j.id IS NULL OR j.status<>'draft' THEN RAISE EXCEPTION 'Documents require an open joining case'; END IF;
   IF TG_OP='UPDATE' THEN
     IF NOT public.zentro_can_access(NEW.manufacturer_id,true) OR (to_jsonb(NEW)-ARRAY['status','review_note','reviewed_by_id','reviewed_at','version'])<>(to_jsonb(OLD)-ARRAY['status','review_note','reviewed_by_id','reviewed_at','version']) OR OLD.status='withdrawn' OR NEW.reviewed_by_id::text<>current_setting('zentro.user_id',true) THEN RAISE EXCEPTION 'Only administrator review may change document status'; END IF;
   ELSIF NEW.status<>'pending' THEN RAISE EXCEPTION 'New documents must await review'; END IF;
 ELSIF TG_TABLE_NAME='People_attendancecorrection' THEN
   IF TG_OP='INSERT' THEN
     IF NOT public.zentro_hr_own(NEW.manufacturer_id,NEW.employee_id) OR NEW.status<>'submitted' OR NEW.departure>clock_timestamp() OR NEW.departure-NEW.arrival>interval '24 hours' THEN RAISE EXCEPTION 'Own past attendance interval required'; END IF;
   ELSE
     IF OLD.status<>'submitted' OR NEW.status NOT IN ('approved','rejected','withdrawn') OR (to_jsonb(NEW)-ARRAY['status','decided_by_id','decided_at','decision_note','version'])<>(to_jsonb(OLD)-ARRAY['status','decided_by_id','decided_at','decision_note','version']) THEN RAISE EXCEPTION 'Attendance correction source is immutable'; END IF;
     IF NEW.status='withdrawn' THEN
       IF NOT public.zentro_hr_own(NEW.manufacturer_id,NEW.employee_id) THEN RAISE EXCEPTION 'Only employee may withdraw'; END IF;
     ELSIF NOT public.zentro_hr_manager(NEW.manufacturer_id,NEW.employee_id) OR NEW.decided_by_id::text<>current_setting('zentro.user_id',true) THEN RAISE EXCEPTION 'Assigned independent manager required'; END IF;
   END IF;
 ELSIF TG_TABLE_NAME='People_payrollrun' THEN
   SELECT * INTO p FROM public."People_payrollpolicy" WHERE id=NEW.policy_id AND manufacturer_id=NEW.manufacturer_id;
   IF NEW.period<>date_trunc('month',NEW.period)::date OR p.effective_from>NEW.period OR NEW.policy_snapshot->>'divisor'<>p.divisor::text OR NEW.policy_snapshot->>'overtime_hourly_rate'<>p.overtime_hourly_rate::text THEN RAISE EXCEPTION 'Exact effective payroll policy required'; END IF;
   IF TG_OP='INSERT' AND NEW.status<>'draft' THEN RAISE EXCEPTION 'Payroll starts as draft'; END IF;
   IF TG_OP='UPDATE' THEN
     IF NEW.period<>OLD.period OR NEW.policy_id<>OLD.policy_id OR NEW.policy_snapshot<>OLD.policy_snapshot OR OLD.status='approved' THEN RAISE EXCEPTION 'Payroll identity and approved run are frozen'; END IF;
     IF NEW.status<>OLD.status AND NOT ((OLD.status='draft' AND NEW.status='submitted') OR (OLD.status='submitted' AND NEW.status IN ('approved','rejected')) OR (OLD.status='rejected' AND NEW.status='draft')) THEN RAISE EXCEPTION 'Invalid payroll transition'; END IF;
     IF NEW.status IN ('approved','rejected') AND (NEW.reviewed_by_id::text<>current_setting('zentro.user_id',true) OR NEW.created_by_id=NEW.reviewed_by_id OR EXISTS(SELECT 1 FROM public."People_payrollentry" e WHERE e.run_id=NEW.id AND e.created_by_id=NEW.reviewed_by_id) OR EXISTS(SELECT 1 FROM public."People_hrevent" e WHERE e.kind='payroll' AND e.record_id=NEW.id AND e.action='entry_saved' AND e.actor_id=NEW.reviewed_by_id)) THEN RAISE EXCEPTION 'Independent payroll reviewer required'; END IF;
   END IF;
 ELSIF TG_TABLE_NAME='People_payrollentry' THEN
   SELECT * INTO r FROM public."People_payrollrun" WHERE id=NEW.run_id AND manufacturer_id=NEW.manufacturer_id FOR UPDATE;
   IF r.id IS NULL OR r.status<>'draft' OR NEW.paid_days>(r.policy_snapshot->>'divisor')::numeric THEN RAISE EXCEPTION 'Editable payroll and bounded paid days required'; END IF;
   IF TG_OP='UPDATE' AND (NEW.run_id<>OLD.run_id OR NEW.employee_id<>OLD.employee_id) THEN RAISE EXCEPTION 'Payroll entry identity is immutable'; END IF;
   FOR component IN SELECT * FROM jsonb_array_elements(NEW.additions) LOOP IF (component->>'amount')::numeric<0 THEN RAISE EXCEPTION 'Negative addition'; END IF;extra=extra+(component->>'amount')::numeric; END LOOP;
   FOR component IN SELECT * FROM jsonb_array_elements(NEW.deductions) LOOP IF (component->>'amount')::numeric<0 THEN RAISE EXCEPTION 'Negative deduction'; END IF;deduction=deduction+(component->>'amount')::numeric; END LOOP;
   expected=round(NEW.monthly_salary*NEW.paid_days/(r.policy_snapshot->>'divisor')::numeric,2)+round(NEW.overtime_hours*(r.policy_snapshot->>'overtime_hourly_rate')::numeric,2)+extra;
   IF NEW.gross<>expected OR NEW.deduction_total<>deduction OR NEW.net<>expected-deduction THEN RAISE EXCEPTION 'Exact payroll calculation required'; END IF;
 END IF;
 RETURN NEW; END $$""")
 for name in TABLES:
  sql(f'CREATE TRIGGER hr_{name}_guard BEFORE INSERT OR UPDATE OR DELETE ON "People_{name}" FOR EACH ROW EXECUTE FUNCTION public.zentro_hr_guard()')
  verbs='SELECT,INSERT' if name in ['hrevent','payrollpolicy'] else 'SELECT,INSERT,UPDATE'
  sql(f"""DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN GRANT {verbs} ON "People_{name}" TO zentro_manufacturer_app; GRANT USAGE ON SEQUENCE "People_{name}_id_seq" TO zentro_manufacturer_app; END IF; END $$""")

class Migration(migrations.Migration):
 dependencies=[('People','0004_hrevent_joining_joiningfile_payrollpolicy_payrollrun_and_more')]
 operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
