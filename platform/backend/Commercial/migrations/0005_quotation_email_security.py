from django.db import migrations

def enable(apps,editor):
 if editor.connection.vendor!='postgresql':return
 sql=editor.execute
 sql('ALTER TABLE "Commercial_quotationemail" ADD CONSTRAINT commercial_mail_document_tenant FOREIGN KEY(document_id,manufacturer_id) REFERENCES "Commercial_document"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
 sql('ALTER TABLE "Commercial_quotationemailevent" ADD CONSTRAINT commercial_mail_event_tenant FOREIGN KEY(delivery_id,manufacturer_id) REFERENCES "Commercial_quotationemail"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
 worker="current_setting('zentro.notification_worker',true)='on'"
 for name in ['quotationemail','quotationemailevent']:
  table='Commercial_'+name;sql(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
  sql(f'CREATE POLICY quotation_mail_read ON "{table}" FOR SELECT USING (public.zentro_can_access(manufacturer_id) OR ({worker}))')
  sql(f'CREATE POLICY quotation_mail_insert ON "{table}" FOR INSERT WITH CHECK (public.zentro_can_access(manufacturer_id) OR ({worker}))')
  if name=='quotationemail':sql(f'CREATE POLICY quotation_mail_update ON "{table}" FOR UPDATE USING ({worker}) WITH CHECK ({worker})')
 sql("""CREATE FUNCTION public.zentro_quotation_mail_guard() RETURNS trigger LANGUAGE plpgsql AS $$
 DECLARE d public."Commercial_document"; BEGIN
 IF TG_OP='DELETE' OR (TG_TABLE_NAME='Commercial_quotationemailevent' AND TG_OP<>'INSERT') THEN RAISE EXCEPTION 'Quotation delivery history is retained'; END IF;
 IF TG_TABLE_NAME='Commercial_quotationemailevent' THEN RETURN NEW; END IF;
 IF TG_OP='INSERT' THEN
  IF NEW.requested_by_id::text<>current_setting('zentro.user_id',true) OR NOT public.zentro_can_access(NEW.manufacturer_id) OR NEW.status<>'pending' OR NEW.version<>0 THEN RAISE EXCEPTION 'Actor-bound pending quotation email required'; END IF;
  SELECT * INTO d FROM public."Commercial_document" WHERE id=NEW.document_id AND manufacturer_id=NEW.manufacturer_id;
  IF d.id IS NULL OR d.kind<>'quotation' OR d.status NOT IN ('approved','issued') OR d.version<>NEW.source_version OR d.customer_email<>NEW.recipient OR d.valid_until<CURRENT_DATE OR d.valid_until IS NULL THEN RAISE EXCEPTION 'Current approved quotation and exact recipient required'; END IF;
 ELSE
  IF current_setting('zentro.notification_worker',true)<>'on' OR NEW.version<>OLD.version+1 OR (to_jsonb(NEW)-ARRAY['status','lease','lease_until','version','sent_at'])<>(to_jsonb(OLD)-ARRAY['status','lease','lease_until','version','sent_at']) THEN RAISE EXCEPTION 'Quotation email source is immutable'; END IF;
  IF NOT ((OLD.status='pending' AND NEW.status='processing') OR (OLD.status='processing' AND NEW.status IN ('sent','local_saved','uncertain','skipped'))) THEN RAISE EXCEPTION 'Invalid quotation delivery transition'; END IF;
 END IF;
 IF (NEW.status='processing') IS DISTINCT FROM (NEW.lease IS NOT NULL AND NEW.lease_until IS NOT NULL) THEN RAISE EXCEPTION 'Processing requires an exclusive lease'; END IF;
 RETURN NEW; END $$""")
 for name in ['quotationemail','quotationemailevent']:
  sql(f'CREATE TRIGGER quotation_mail_guard BEFORE INSERT OR UPDATE OR DELETE ON "Commercial_{name}" FOR EACH ROW EXECUTE FUNCTION public.zentro_quotation_mail_guard()')
  verbs='SELECT,INSERT,UPDATE' if name=='quotationemail' else 'SELECT,INSERT'
  sql(f"""DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN GRANT {verbs} ON "Commercial_{name}" TO zentro_manufacturer_app;GRANT USAGE ON SEQUENCE "Commercial_{name}_id_seq" TO zentro_manufacturer_app;END IF;END $$""")
class Migration(migrations.Migration):
 dependencies=[('Commercial','0004_quotationemail_quotationemailevent_and_more')]
 operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
