from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for child in ['account','financialyear']:
        sql(f'ALTER TABLE "Accounting_{child}" ADD CONSTRAINT accounting_{child}_book_tenant FOREIGN KEY (book_id,manufacturer_id) REFERENCES "Accounting_book"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    for field,target in [('book','book'),('financial_year','financialyear'),('account','account')]:
        sql(f'ALTER TABLE "Accounting_configurationevent" ADD CONSTRAINT accounting_event_{target}_tenant FOREIGN KEY ({field}_id,manufacturer_id) REFERENCES "Accounting_{target}"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    for table in ['book','financialyear','account','configurationevent']:
        name=f'"Accounting_{table}"';access='public.zentro_can_access(manufacturer_id,true)'
        sql(f'ALTER TABLE {name} ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE {name} FORCE ROW LEVEL SECURITY')
        sql(f'CREATE POLICY accounting_read ON {name} FOR SELECT USING ({access})')
        sql(f'CREATE POLICY accounting_insert ON {name} FOR INSERT WITH CHECK ({access})')
        if table!='configurationevent':sql(f'CREATE POLICY accounting_update ON {name} FOR UPDATE USING ({access}) WITH CHECK ({access})')
    sql('''CREATE FUNCTION public.zentro_accounting_configuration_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE previous jsonb; incoming jsonb; key text; parent_active boolean; BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Deactivate accounting configuration; retain its history'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) THEN RAISE EXCEPTION 'Manufacturer Admin context required'; END IF;
      incoming=to_jsonb(NEW);
      IF TG_OP='INSERT' THEN
        IF NEW.version<>0 THEN RAISE EXCEPTION 'New accounting configuration starts at version zero'; END IF;
      ELSE
        IF NEW.manufacturer_id<>OLD.manufacturer_id OR NEW.id<>OLD.id OR NEW.version<>OLD.version+1 THEN
          RAISE EXCEPTION 'Accounting identity is permanent and version must advance';
        END IF;
        previous=to_jsonb(OLD);
        FOREACH key IN ARRAY CASE TG_TABLE_NAME WHEN 'Accounting_book' THEN ARRAY['code','currency']
          WHEN 'Accounting_financialyear' THEN ARRAY['book_id','starts_on','ends_on'] ELSE ARRAY['book_id','code','account_type'] END LOOP
          IF incoming->key IS DISTINCT FROM previous->key THEN RAISE EXCEPTION 'Accounting reference identity is permanent'; END IF;
        END LOOP;
      END IF;
      IF TG_TABLE_NAME<>'Accounting_book' THEN
        SELECT active INTO parent_active FROM public."Accounting_book" WHERE id=(incoming->>'book_id')::bigint AND manufacturer_id=NEW.manufacturer_id FOR UPDATE;
        IF NOT FOUND OR NOT parent_active THEN RAISE EXCEPTION 'An active book of the same manufacturer is required'; END IF;
      END IF;
      IF TG_TABLE_NAME='Accounting_financialyear' THEN
        IF (incoming->>'starts_on')::date<DATE '1900-04-01' OR (incoming->>'ends_on')::date>DATE '9998-03-31'
          OR extract(month FROM (incoming->>'starts_on')::date)<>4 OR extract(day FROM (incoming->>'starts_on')::date)<>1
          OR (incoming->>'ends_on')::date<>((incoming->>'starts_on')::date+interval '1 year'-interval '1 day')::date
        THEN RAISE EXCEPTION 'Financial year must run from 1 April to the following 31 March'; END IF;
      ELSE
        IF incoming->>'code' !~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,29}$' OR length(btrim(incoming->>'name'))<3
          OR length(incoming->>'description')>2000 THEN RAISE EXCEPTION 'Accounting code, name and description are invalid'; END IF;
      END IF;
      RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_accounting_event_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE expected jsonb; BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Accounting history is append-only'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) OR NEW.actor_id::text IS DISTINCT FROM current_setting('zentro.user_id',true)
        OR length(btrim(NEW.reason))<10 OR length(NEW.reason)>2000
        OR num_nonnulls(NEW.book_id,NEW.financial_year_id,NEW.account_id)<>1 THEN RAISE EXCEPTION 'Accounting audit actor, reason and target required'; END IF;
      IF NEW.book_id IS NOT NULL THEN
        SELECT to_jsonb(b)-'manufacturer_id' INTO expected FROM public."Accounting_book" b WHERE b.id=NEW.book_id AND b.manufacturer_id=NEW.manufacturer_id;
      ELSIF NEW.financial_year_id IS NOT NULL THEN
        SELECT to_jsonb(y)-'manufacturer_id' INTO expected FROM public."Accounting_financialyear" y WHERE y.id=NEW.financial_year_id AND y.manufacturer_id=NEW.manufacturer_id;
      ELSE
        SELECT to_jsonb(a)-'manufacturer_id' INTO expected FROM public."Accounting_account" a WHERE a.id=NEW.account_id AND a.manufacturer_id=NEW.manufacturer_id;
      END IF;
      IF expected IS NULL OR (expected->>'version')::integer<>NEW.version OR NEW.snapshot IS DISTINCT FROM expected THEN
        RAISE EXCEPTION 'Accounting audit must capture the exact current tenant revision'; END IF;
      NEW.created_at=clock_timestamp(); RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_accounting_audit_required() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE field text; BEGIN
      field=CASE TG_TABLE_NAME WHEN 'Accounting_book' THEN 'book_id' WHEN 'Accounting_financialyear' THEN 'financial_year_id' ELSE 'account_id' END;
      IF NOT EXISTS(SELECT 1 FROM public."Accounting_configurationevent" e WHERE (to_jsonb(e)->>field)=NEW.id::text AND e.version=NEW.version AND e.manufacturer_id=NEW.manufacturer_id)
        THEN RAISE EXCEPTION 'Every accounting configuration revision requires an exact audit snapshot'; END IF;
      RETURN NEW;
    END $$''')
    for table in ['book','financialyear','account']:
        sql(f'CREATE TRIGGER accounting_configuration_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_{table}" FOR EACH ROW EXECUTE FUNCTION public.zentro_accounting_configuration_guard()')
        sql(f'CREATE CONSTRAINT TRIGGER accounting_audit_required AFTER INSERT OR UPDATE ON "Accounting_{table}" DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_accounting_audit_required()')
    sql('CREATE TRIGGER accounting_event_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_configurationevent" FOR EACH ROW EXECUTE FUNCTION public.zentro_accounting_event_guard()')
    sql('''DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN
      GRANT SELECT,INSERT,UPDATE ON "Accounting_book","Accounting_financialyear","Accounting_account" TO zentro_manufacturer_app;
      GRANT SELECT,INSERT ON "Accounting_configurationevent" TO zentro_manufacturer_app;
      GRANT USAGE ON SEQUENCE "Accounting_book_id_seq","Accounting_financialyear_id_seq","Accounting_account_id_seq","Accounting_configurationevent_id_seq" TO zentro_manufacturer_app;
    END IF; END $$''')


class Migration(migrations.Migration):
    dependencies=[('Accounting','0001_initial'),('core','0003_business_rls')]
    operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
