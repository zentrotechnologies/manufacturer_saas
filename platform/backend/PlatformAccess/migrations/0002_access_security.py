from django.db import migrations


def seed_existing(apps, schema_editor):
    # Retain existing local pilots without inventing a paid contract or dates.
    Entitlement = apps.get_model('PlatformAccess', 'Entitlement')
    for tenant in apps.get_model('core', 'Manufacturer').objects.all():
        Entitlement.objects.get_or_create(manufacturer_id=tenant.pk, defaults={
            'mode': 'local_pilot', 'notes': 'Existing development pilot. Configure real access terms before production.'})


def enable(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    sql = schema_editor.execute
    sql('''CREATE FUNCTION public.zentro_access_admin() RETURNS boolean LANGUAGE sql STABLE AS $$
      SELECT EXISTS (SELECT 1 FROM public.auth_user WHERE id::text=current_setting('zentro.user_id',true) AND is_active AND is_superuser)
    $$''')
    sql('''CREATE FUNCTION public.zentro_license_allows(tenant_id bigint, allow_pilot boolean DEFAULT false)
      RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
      SELECT EXISTS (SELECT 1 FROM public."PlatformAccess_entitlement" e JOIN public.core_manufacturer t ON t.id=e.manufacturer_id
        WHERE t.id=tenant_id AND t.active AND
        ((e.mode='active' AND e.valid_from<=CURRENT_TIMESTAMP AND e.valid_until>CURRENT_TIMESTAMP)
         OR (e.mode='local_pilot' AND allow_pilot))
        AND NOT EXISTS (SELECT 1 FROM public."PlatformAccess_invoice" i WHERE i.manufacturer_id=t.id
          AND i.status='issued' AND i.due_at<=CURRENT_TIMESTAMP AND i.paid_amount<i.amount))
    $$''')
    sql('''CREATE OR REPLACE FUNCTION public.zentro_can_access(tenant_id bigint, writing boolean DEFAULT false)
      RETURNS boolean LANGUAGE sql STABLE AS $$
      SELECT tenant_id::text=current_setting('zentro.manufacturer_id',true)
      AND public.zentro_license_allows(tenant_id,current_setting('zentro.local_pilot',true)='on')
      AND EXISTS (SELECT 1 FROM public.core_membership m JOIN public.core_manufacturer t ON t.id=m.manufacturer_id
        JOIN public.auth_user u ON u.id=m.user_id WHERE m.manufacturer_id=tenant_id
        AND m.user_id::text=current_setting('zentro.user_id',true) AND m.active AND t.active AND u.is_active
        AND (NOT writing OR m.role='admin'))
    $$''')
    sql('''CREATE FUNCTION public.zentro_provision_access() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
      SET search_path=pg_catalog,public AS $$ BEGIN
      INSERT INTO public."PlatformAccess_entitlement"(manufacturer_id,mode,plan_name,notes,version,updated_at)
        VALUES(NEW.id,'setup_required','','',0,CURRENT_TIMESTAMP);
      RETURN NEW; END $$''')
    sql('REVOKE ALL ON FUNCTION public.zentro_provision_access() FROM PUBLIC')
    sql('CREATE TRIGGER manufacturer_access_provision AFTER INSERT ON core_manufacturer FOR EACH ROW EXECUTE FUNCTION public.zentro_provision_access()')
    sql('ALTER TABLE "PlatformAccess_invoice" ADD CONSTRAINT access_invoice_tenant_key UNIQUE(id,manufacturer_id)')
    sql('ALTER TABLE "PlatformAccess_payment" ADD CONSTRAINT access_payment_tenant_key UNIQUE(id,manufacturer_id)')
    for name in ['entitlement','invoice','payment','event','numbersequence']:
        table=f'"PlatformAccess_{name}"'
        sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        read="public.zentro_access_admin() OR (manufacturer_id::text=current_setting('zentro.manufacturer_id',true) AND EXISTS (SELECT 1 FROM core_membership m JOIN auth_user u ON u.id=m.user_id WHERE m.manufacturer_id=manufacturer_id AND m.user_id::text=current_setting('zentro.user_id',true) AND m.active AND m.role='admin' AND u.is_active))"
        # Correlate explicitly: an unqualified manufacturer_id would bind to m.
        read=read.replace('m.manufacturer_id=manufacturer_id', f'm.manufacturer_id={table}.manufacturer_id')
        sql(f'CREATE POLICY access_read ON {table} FOR SELECT USING ({read})')
        actor={'invoice':'created_by_id','payment':'actor_id','event':'actor_id'}.get(name)
        write='public.zentro_access_admin()'
        if actor:write+=f" AND {actor}::text=current_setting('zentro.user_id',true)"
        sql(f'CREATE POLICY access_insert ON {table} FOR INSERT WITH CHECK ({write})')
        if name in ['entitlement','invoice','numbersequence']:
            sql(f'CREATE POLICY access_update ON {table} FOR UPDATE USING (public.zentro_access_admin()) WITH CHECK (public.zentro_access_admin())')
    for name in ['payment','event']:
        sql(f'ALTER TABLE "PlatformAccess_{name}" ADD CONSTRAINT access_{name}_invoice_tenant FOREIGN KEY(invoice_id,manufacturer_id) REFERENCES "PlatformAccess_invoice"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql('ALTER TABLE "PlatformAccess_payment" ADD CONSTRAINT access_reversal_tenant FOREIGN KEY(original_id,manufacturer_id) REFERENCES "PlatformAccess_payment"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql('''CREATE FUNCTION public.zentro_access_invoice_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF TG_OP='UPDATE' THEN
        IF (NEW.manufacturer_id,NEW.reference,NEW.created_by_id,NEW.created_at,NEW.client_request_id,NEW.request_hash)
          IS DISTINCT FROM (OLD.manufacturer_id,OLD.reference,OLD.created_by_id,OLD.created_at,OLD.client_request_id,OLD.request_hash)
          THEN RAISE EXCEPTION 'Subscription invoice identity is immutable'; END IF;
        IF OLD.status<>'draft' AND (to_jsonb(NEW)-ARRAY['status','version','updated_at','paid_amount'])
          IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','updated_at','paid_amount'])
          THEN RAISE EXCEPTION 'Issued subscription terms are frozen'; END IF;
        IF (OLD.status='void' AND NEW.status<>'void') OR (OLD.status='issued' AND NEW.status NOT IN ('issued','void'))
          THEN RAISE EXCEPTION 'Invalid invoice state transition'; END IF;
      END IF;
      IF NEW.status<>'issued' AND NEW.paid_amount<>0 THEN RAISE EXCEPTION 'Only issued invoices can carry settlement'; END IF;
      RETURN NEW; END $$''')
    sql('CREATE TRIGGER access_invoice_guard BEFORE INSERT OR UPDATE ON "PlatformAccess_invoice" FOR EACH ROW EXECUTE FUNCTION public.zentro_access_invoice_guard()')
    sql('''CREATE FUNCTION public.zentro_access_payment_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE invoice_status text; original_time timestamptz;
      BEGIN
        SELECT status INTO invoice_status FROM "PlatformAccess_invoice" WHERE id=NEW.invoice_id FOR UPDATE;
        IF invoice_status IS DISTINCT FROM 'issued' OR NEW.occurred_at>clock_timestamp()
          THEN RAISE EXCEPTION 'Payment requires an issued invoice and actual settlement time'; END IF;
        IF NEW.original_id IS NOT NULL THEN
          SELECT occurred_at INTO original_time FROM "PlatformAccess_payment" WHERE id=NEW.original_id;
          IF NEW.occurred_at<original_time THEN RAISE EXCEPTION 'Correction predates original payment'; END IF;
        END IF;
        RETURN NEW; END $$''')
    sql('CREATE TRIGGER access_payment_guard BEFORE INSERT ON "PlatformAccess_payment" FOR EACH ROW EXECUTE FUNCTION public.zentro_access_payment_guard()')
    sql('''CREATE FUNCTION public.zentro_access_reconcile() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
      SET search_path=pg_catalog,public AS $$
      DECLARE invoice_key bigint; total numeric; invoice_row public."PlatformAccess_invoice"%%ROWTYPE;
      BEGIN
        IF TG_TABLE_NAME='PlatformAccess_invoice' THEN invoice_key=NEW.id; ELSE invoice_key=NEW.invoice_id; END IF;
        SELECT * INTO invoice_row FROM public."PlatformAccess_invoice" WHERE id=invoice_key;
        SELECT COALESCE(sum(CASE WHEN kind='payment' THEN amount ELSE -amount END),0) INTO total
          FROM public."PlatformAccess_payment" WHERE invoice_id=invoice_key;
        IF total IS DISTINCT FROM invoice_row.paid_amount OR total<0 OR total>invoice_row.amount
          OR (total<>0 AND invoice_row.status<>'issued') THEN RAISE EXCEPTION 'Subscription settlement does not reconcile'; END IF;
        IF EXISTS (SELECT 1 FROM public."PlatformAccess_payment" p LEFT JOIN public."PlatformAccess_payment" o ON o.id=p.original_id
          WHERE p.invoice_id=invoice_key AND p.kind='reversal' AND (o.kind IS DISTINCT FROM 'payment'
            OR o.invoice_id IS DISTINCT FROM p.invoice_id OR o.amount IS DISTINCT FROM p.amount))
          THEN RAISE EXCEPTION 'Correction reversal must exactly match its original payment'; END IF;
        RETURN NULL; END $$''')
    sql('REVOKE ALL ON FUNCTION public.zentro_access_reconcile() FROM PUBLIC')
    for name in ['invoice','payment']:
        sql(f'CREATE CONSTRAINT TRIGGER access_{name}_reconcile AFTER INSERT OR UPDATE ON "PlatformAccess_{name}" DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_access_reconcile()')


class Migration(migrations.Migration):
    dependencies=[('PlatformAccess','0001_initial'),('core','0004_manufacturer_address_manufacturer_brand_tagline_and_more')]
    # Install policies before backfilling: deferred FK events from existing
    # manufacturer rows would otherwise prevent ALTER TABLE in this transaction.
    operations=[migrations.RunPython(enable),migrations.RunPython(seed_existing,migrations.RunPython.noop)]
