from django.db import migrations

LINKS={
 'document':[('source_id','ManufacturingSupply_document'),('package_id','ManufacturingEngineering_package'),('vendor_id','ManufacturingMasters_party'),('from_location_id','ManufacturingSupply_location'),('to_location_id','ManufacturingSupply_location')],
 'line':[('document_id','ManufacturingSupply_document'),('item_id','ManufacturingMasters_item'),('source_line_id','ManufacturingSupply_line')],
 'balance':[('item_id','ManufacturingMasters_item'),('location_id','ManufacturingSupply_location')],
 'movement':[('balance_id','ManufacturingSupply_balance'),('document_id','ManufacturingSupply_document')],
 'event':[('document_id','ManufacturingSupply_document'),('location_id','ManufacturingSupply_location')],
 'attachment':[('document_id','ManufacturingSupply_document')],
}


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table in ['ManufacturingMasters_party','ManufacturingSupply_document','ManufacturingSupply_line','ManufacturingSupply_location','ManufacturingSupply_balance']:
        sql(f'ALTER TABLE "{table}" ADD CONSTRAINT {table.lower()}_supply_key UNIQUE(id,manufacturer_id)')
    sql('ALTER TABLE "ManufacturingSupply_line" ADD CONSTRAINT supply_line_item_key UNIQUE(id,item_id,manufacturer_id)')
    sql('ALTER TABLE "ManufacturingSupply_line" ADD CONSTRAINT supply_source_item_match FOREIGN KEY(source_line_id,item_id,manufacturer_id) REFERENCES "ManufacturingSupply_line"(id,item_id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    for name in ['document','line','location','balance','movement','event','attachment','numbersequence']:
        table=f'"ManufacturingSupply_{name}"'
        for column,parent in LINKS.get(name,[]):sql(f'ALTER TABLE {table} ADD CONSTRAINT supply_{name}_{column}_tenant FOREIGN KEY({column},manufacturer_id) REFERENCES "{parent}"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
        sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        read='public.zentro_can_access(manufacturer_id)';write='public.zentro_can_access(manufacturer_id,true)'
        sql(f'CREATE POLICY tenant_read ON {table} FOR SELECT USING ({read})')
        if name=='line':write+=' AND EXISTS (SELECT 1 FROM "ManufacturingSupply_document" d WHERE d.id=document_id AND d.manufacturer_id="ManufacturingSupply_line".manufacturer_id AND d.status=\'draft\')'
        if name in ['balance','movement']:write+=" AND current_setting('zentro.stock_posting',true)='on'"
        actor={'document':'created_by_id','movement':'actor_id','event':'actor_id','attachment':'uploaded_by_id'}.get(name)
        insert=write+(f" AND {actor}::text=current_setting('zentro.user_id',true)" if actor else '')
        sql(f'CREATE POLICY tenant_insert ON {table} FOR INSERT WITH CHECK ({insert})')
        if name in ['document','line','location','balance','numbersequence']:sql(f'CREATE POLICY tenant_update ON {table} FOR UPDATE USING ({write}) WITH CHECK ({write})')
        if name=='line':sql(f'CREATE POLICY tenant_delete ON {table} FOR DELETE USING ({write})')
    sql('''CREATE FUNCTION public.zentro_supply_freeze() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT (CASE OLD.status
        WHEN 'draft' THEN NEW.status IN ('draft','submitted','cancelled')
        WHEN 'submitted' THEN NEW.status IN ('submitted','approved','rejected','draft','cancelled')
        WHEN 'approved' THEN NEW.status IN ('approved','draft','issued','posted','closed','cancelled')
        WHEN 'issued' THEN NEW.status IN ('issued','closed','cancelled')
        WHEN 'rejected' THEN NEW.status IN ('rejected','draft','cancelled')
        WHEN 'closed' THEN NEW.status IN ('closed','issued','approved')
        WHEN 'posted' THEN NEW.status='posted'
        WHEN 'cancelled' THEN NEW.status='cancelled'
        ELSE false END) THEN RAISE EXCEPTION 'Invalid purchasing/inventory state transition'; END IF;
      IF OLD.status <> 'draft' AND (to_jsonb(NEW)-ARRAY['status','version','updated_at','close_reason']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','updated_at','close_reason'])
        THEN RAISE EXCEPTION 'Supply document content is locked outside draft'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER supply_freeze BEFORE UPDATE ON "ManufacturingSupply_document" FOR EACH ROW EXECUTE FUNCTION public.zentro_supply_freeze()')
    sql('''CREATE FUNCTION public.zentro_supply_balance_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF current_setting('zentro.stock_posting',true) IS DISTINCT FROM 'on' THEN RAISE EXCEPTION 'Use an atomic stock posting'; END IF;
      IF TG_OP='UPDATE' AND (to_jsonb(NEW)-ARRAY['quantity','reserved','version']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['quantity','reserved','version']) THEN RAISE EXCEPTION 'Stock identity is immutable'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER supply_balance_guard BEFORE INSERT OR UPDATE ON "ManufacturingSupply_balance" FOR EACH ROW EXECUTE FUNCTION public.zentro_supply_balance_guard()')
    sql('''CREATE FUNCTION public.zentro_supply_movement_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE actual numeric;
    BEGIN
      IF current_setting('zentro.stock_posting',true) IS DISTINCT FROM 'on' THEN RAISE EXCEPTION 'Use an atomic stock posting'; END IF;
      SELECT quantity INTO actual FROM "ManufacturingSupply_balance" WHERE id=NEW.balance_id AND manufacturer_id=NEW.manufacturer_id;
      IF actual IS DISTINCT FROM NEW.balance_after THEN RAISE EXCEPTION 'Ledger does not match the stock balance'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER supply_movement_guard BEFORE INSERT ON "ManufacturingSupply_movement" FOR EACH ROW EXECUTE FUNCTION public.zentro_supply_movement_guard()')
    sql('''CREATE FUNCTION public.zentro_supply_line_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE doc_status text; doc_source bigint; parent_document bigint;
    BEGIN
      SELECT status,source_id INTO doc_status,doc_source FROM "ManufacturingSupply_document" WHERE id=NEW.document_id AND manufacturer_id=NEW.manufacturer_id;
      IF doc_status IS DISTINCT FROM 'draft' THEN RAISE EXCEPTION 'Only draft document lines can change'; END IF;
      IF NEW.source_line_id IS NOT NULL THEN
        SELECT document_id INTO parent_document FROM "ManufacturingSupply_line" WHERE id=NEW.source_line_id AND manufacturer_id=NEW.manufacturer_id;
        IF parent_document IS DISTINCT FROM doc_source THEN RAISE EXCEPTION 'Line must belong to the selected source document'; END IF;
      ELSIF doc_source IS NOT NULL THEN RAISE EXCEPTION 'Select a source line'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER supply_line_guard BEFORE INSERT OR UPDATE ON "ManufacturingSupply_line" FOR EACH ROW EXECUTE FUNCTION public.zentro_supply_line_guard()')


def disable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table,name in [('document','freeze'),('balance','balance_guard'),('movement','movement_guard'),('line','line_guard')]:
        sql(f'DROP TRIGGER supply_{name} ON "ManufacturingSupply_{table}"');sql(f'DROP FUNCTION public.zentro_supply_{name}()')
    sql('ALTER TABLE "ManufacturingSupply_line" DROP CONSTRAINT supply_source_item_match')
    for name in ['document','line','location','balance','movement','event','attachment','numbersequence']:
        table=f'"ManufacturingSupply_{name}"'
        for policy in ['tenant_read','tenant_insert','tenant_update','tenant_delete']:sql(f'DROP POLICY IF EXISTS {policy} ON {table}')
        sql(f'ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY');sql(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')
        for column,parent in LINKS.get(name,[]):sql(f'ALTER TABLE {table} DROP CONSTRAINT supply_{name}_{column}_tenant')
    sql('ALTER TABLE "ManufacturingSupply_line" DROP CONSTRAINT supply_line_item_key')
    for table in ['ManufacturingMasters_party','ManufacturingSupply_document','ManufacturingSupply_line','ManufacturingSupply_location','ManufacturingSupply_balance']:
        sql(f'ALTER TABLE "{table}" DROP CONSTRAINT {table.lower()}_supply_key')


class Migration(migrations.Migration):
    dependencies=[('ManufacturingSupply','0001_initial'),('ManufacturingEngineering','0002_tenant_security')]
    operations=[migrations.RunPython(enable,disable)]
