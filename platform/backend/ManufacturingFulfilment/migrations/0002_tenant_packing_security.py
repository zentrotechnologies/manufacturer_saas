from django.db import migrations

PARENTS={'pack':[('order_id','Commercial_document')],
    'packline':[('pack_id','ManufacturingFulfilment_pack'),('order_line_id','Commercial_line'),('output_id','ManufacturingProduction_outputreport'),('balance_id','ManufacturingSupply_balance')],
    'event':[('pack_id','ManufacturingFulfilment_pack')],'attachment':[('pack_id','ManufacturingFulfilment_pack')]}
KEYS=[('ManufacturingFulfilment_pack','fulfilment_pack_key'),('ManufacturingFulfilment_packline','fulfilment_line_key')]


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table,name in KEYS:sql(f'ALTER TABLE "{table}" ADD CONSTRAINT {name} UNIQUE(id,manufacturer_id)')
    for name in ['pack','packline','event','attachment','numbersequence']:
        table=f'"ManufacturingFulfilment_{name}"'
        for column,parent in PARENTS.get(name,[]):sql(f'ALTER TABLE {table} ADD CONSTRAINT fulfilment_{name}_{column}_tenant FOREIGN KEY({column},manufacturer_id) REFERENCES "{parent}"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
        sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        read='public.zentro_can_access(manufacturer_id)';write='public.zentro_can_access(manufacturer_id,true)'
        sql(f'CREATE POLICY tenant_read ON {table} FOR SELECT USING ({read})')
        draft='EXISTS (SELECT 1 FROM "ManufacturingFulfilment_pack" p WHERE p.id=pack_id AND p.status=\'draft\')'
        insert=write
        if name=='packline':insert+=f' AND {draft} AND held_quantity=0'
        actor={'pack':'created_by_id','event':'actor_id','attachment':'uploaded_by_id'}.get(name)
        if actor:insert+=f" AND {actor}::text=current_setting('zentro.user_id',true)"
        sql(f'CREATE POLICY tenant_insert ON {table} FOR INSERT WITH CHECK ({insert})')
        if name in ['pack','packline','numbersequence']:sql(f'CREATE POLICY tenant_update ON {table} FOR UPDATE USING ({write}) WITH CHECK ({write})')
        if name=='packline':sql(f'CREATE POLICY tenant_delete ON {table} FOR DELETE USING ({write} AND {draft} AND held_quantity=0)')
    sql('''CREATE FUNCTION public.zentro_packing_freeze() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF (NEW.manufacturer_id,NEW.order_id,NEW.reference,NEW.client_request_id,NEW.request_hash,NEW.order_snapshot,NEW.created_by_id,NEW.created_at)
         IS DISTINCT FROM (OLD.manufacturer_id,OLD.order_id,OLD.reference,OLD.client_request_id,OLD.request_hash,OLD.order_snapshot,OLD.created_by_id,OLD.created_at)
      THEN RAISE EXCEPTION 'Packing source identity is immutable'; END IF;
      IF NOT (CASE OLD.status
        WHEN 'draft' THEN NEW.status IN ('draft','submitted','cancelled')
        WHEN 'submitted' THEN NEW.status IN ('submitted','draft','packed','rejected','cancelled')
        WHEN 'packed' THEN NEW.status IN ('packed','draft')
        WHEN 'rejected' THEN NEW.status IN ('rejected','draft','cancelled')
        WHEN 'cancelled' THEN NEW.status='cancelled'
        ELSE false END) THEN RAISE EXCEPTION 'Invalid packing state transition'; END IF;
      IF OLD.status<>'draft' AND (to_jsonb(NEW)-ARRAY['status','version','updated_at','packed_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','updated_at','packed_at'])
      THEN RAISE EXCEPTION 'Submitted packing contents and measurements are frozen'; END IF;
      IF NEW.status='packed' AND (NEW.packed_at IS NULL OR NOT EXISTS (SELECT 1 FROM "ManufacturingFulfilment_packline" WHERE pack_id=NEW.id)
        OR EXISTS (SELECT 1 FROM "ManufacturingFulfilment_packline" WHERE pack_id=NEW.id AND held_quantity<>quantity))
      THEN RAISE EXCEPTION 'Packed goods require complete stock holds'; END IF;
      IF NEW.status IN ('draft','cancelled','rejected','submitted') AND EXISTS (SELECT 1 FROM "ManufacturingFulfilment_packline" WHERE pack_id=NEW.id AND held_quantity<>0)
      THEN RAISE EXCEPTION 'Release packing holds before reopening or cancellation'; END IF;
      IF OLD.status=NEW.status AND NEW.packed_at IS DISTINCT FROM OLD.packed_at THEN RAISE EXCEPTION 'Packing date changes only during packing or unpacking'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER fulfilment_pack_freeze BEFORE UPDATE ON "ManufacturingFulfilment_pack" FOR EACH ROW EXECUTE FUNCTION public.zentro_packing_freeze()')
    sql('''CREATE FUNCTION public.zentro_packing_line_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE current_status text; order_id bigint; line_order bigint; output_item bigint; output_lot text; stock_item bigint; stock_lot text;
    BEGIN
      SELECT p.status,p.order_id INTO current_status,order_id FROM "ManufacturingFulfilment_pack" p WHERE p.id=NEW.pack_id;
      SELECT document_id INTO line_order FROM "Commercial_line" WHERE id=NEW.order_line_id;
      SELECT j.output_item_id,o.lot INTO output_item,output_lot FROM "ManufacturingProduction_outputreport" o JOIN "ManufacturingProduction_job" j ON j.id=o.job_id WHERE o.id=NEW.output_id;
      SELECT item_id,lot INTO stock_item,stock_lot FROM "ManufacturingSupply_balance" WHERE id=NEW.balance_id;
      IF order_id IS DISTINCT FROM line_order OR stock_item IS DISTINCT FROM output_item OR stock_lot IS DISTINCT FROM output_lot
      THEN RAISE EXCEPTION 'Packing source, order and stock identity must match'; END IF;
      IF TG_OP='INSERT' THEN
        IF current_status<>'draft' OR NEW.held_quantity<>0 THEN RAISE EXCEPTION 'Add unreserved contents to a draft package only'; END IF;
      ELSIF current_status='draft' THEN
        IF NEW.held_quantity<>0 OR OLD.held_quantity<>0 THEN RAISE EXCEPTION 'Draft contents cannot hold stock'; END IF;
      ELSE
        IF current_setting('zentro.stock_posting',true) IS DISTINCT FROM 'on' OR current_status NOT IN ('submitted','packed')
          OR (to_jsonb(NEW)-ARRAY['held_quantity']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['held_quantity'])
        THEN RAISE EXCEPTION 'Use controlled packing/unpacking to change stock holds'; END IF;
      END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER fulfilment_line_guard BEFORE INSERT OR UPDATE ON "ManufacturingFulfilment_packline" FOR EACH ROW EXECUTE FUNCTION public.zentro_packing_line_guard()')


def disable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    sql('DROP TRIGGER fulfilment_line_guard ON "ManufacturingFulfilment_packline"');sql('DROP FUNCTION public.zentro_packing_line_guard()')
    sql('DROP TRIGGER fulfilment_pack_freeze ON "ManufacturingFulfilment_pack"');sql('DROP FUNCTION public.zentro_packing_freeze()')
    for name in ['pack','packline','event','attachment','numbersequence']:
        table=f'"ManufacturingFulfilment_{name}"'
        for policy in ['tenant_read','tenant_insert','tenant_update','tenant_delete']:sql(f'DROP POLICY IF EXISTS {policy} ON {table}')
        sql(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')
        for column,parent in PARENTS.get(name,[]):sql(f'ALTER TABLE {table} DROP CONSTRAINT fulfilment_{name}_{column}_tenant')
    for table,name in reversed(KEYS):sql(f'ALTER TABLE "{table}" DROP CONSTRAINT {name}')


class Migration(migrations.Migration):
    dependencies=[('ManufacturingFulfilment','0001_initial'),('ManufacturingProduction','0004_short_completion_guard')]
    operations=[migrations.RunPython(enable,disable)]
