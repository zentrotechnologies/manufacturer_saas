from django.db import migrations

LINKS={
 'job':[('package_id','ManufacturingEngineering_package'),('output_item_id','ManufacturingMasters_item'),('order_line_id','Commercial_line'),('parent_material_id','ManufacturingProduction_material'),('output_location_id','ManufacturingSupply_location')],
 'material':[('job_id','ManufacturingProduction_job'),('source_line_id','ManufacturingEngineering_bomline'),('item_id','ManufacturingMasters_item'),('child_bom_id','ManufacturingEngineering_package')],
 'operation':[('job_id','ManufacturingProduction_job'),('assignee_id','core_membership')],
 'reservation':[('material_id','ManufacturingProduction_material'),('balance_id','ManufacturingSupply_balance')],
 'materialentry':[('job_id','ManufacturingProduction_job'),('material_id','ManufacturingProduction_material'),('reservation_id','ManufacturingProduction_reservation'),('source_issue_id','ManufacturingProduction_materialentry'),('location_id','ManufacturingSupply_location')],
 'operationentry':[('job_id','ManufacturingProduction_job'),('operation_id','ManufacturingProduction_operation'),('source_output_id','ManufacturingProduction_outputreport')],
 'outputreport':[('job_id','ManufacturingProduction_job'),('parent_id','ManufacturingProduction_outputreport'),('location_id','ManufacturingSupply_location')],
 'event':[('job_id','ManufacturingProduction_job')],
 'attachment':[('job_id','ManufacturingProduction_job')],
}

KEYS=[('core_membership','production_member_key','id,manufacturer_id'),
 ('ManufacturingEngineering_bomline','production_bomline_key','id,manufacturer_id'),
 ('ManufacturingEngineering_bomline','production_bomline_item','id,item_id,manufacturer_id'),
 ('ManufacturingEngineering_package','production_package_output','id,output_item_id,manufacturer_id'),
 ('ManufacturingProduction_job','production_job_key','id,manufacturer_id'),
 ('ManufacturingProduction_material','production_material_key','id,manufacturer_id'),
 ('ManufacturingProduction_material','production_material_job','id,job_id,manufacturer_id'),
 ('ManufacturingProduction_material','production_material_child','id,child_bom_id,item_id,manufacturer_id'),
 ('ManufacturingProduction_operation','production_operation_key','id,manufacturer_id'),
 ('ManufacturingProduction_operation','production_operation_job','id,job_id,manufacturer_id'),
 ('ManufacturingProduction_reservation','production_reservation_key','id,manufacturer_id'),
 ('ManufacturingProduction_reservation','production_reservation_material','id,material_id,manufacturer_id'),
 ('ManufacturingProduction_materialentry','production_materialentry_key','id,manufacturer_id'),
 ('ManufacturingProduction_materialentry','production_issue_material','id,material_id,manufacturer_id'),
 ('ManufacturingProduction_outputreport','production_output_key','id,manufacturer_id'),
 ('ManufacturingProduction_outputreport','production_output_job','id,job_id,manufacturer_id')]

EXTRA=[('job','package_output','package_id,output_item_id,manufacturer_id','ManufacturingEngineering_package','id,output_item_id,manufacturer_id'),
 ('job','parent_bom','parent_material_id,package_id,output_item_id,manufacturer_id','ManufacturingProduction_material','id,child_bom_id,item_id,manufacturer_id'),
 ('material','source_item','source_line_id,item_id,manufacturer_id','ManufacturingEngineering_bomline','id,item_id,manufacturer_id'),
 ('materialentry','material_job','material_id,job_id,manufacturer_id','ManufacturingProduction_material','id,job_id,manufacturer_id'),
 ('materialentry','reservation_material','reservation_id,material_id,manufacturer_id','ManufacturingProduction_reservation','id,material_id,manufacturer_id'),
 ('materialentry','issue_material','source_issue_id,material_id,manufacturer_id','ManufacturingProduction_materialentry','id,material_id,manufacturer_id'),
 ('operationentry','operation_job','operation_id,job_id,manufacturer_id','ManufacturingProduction_operation','id,job_id,manufacturer_id'),
 ('operationentry','output_job','source_output_id,job_id,manufacturer_id','ManufacturingProduction_outputreport','id,job_id,manufacturer_id'),
 ('outputreport','parent_job','parent_id,job_id,manufacturer_id','ManufacturingProduction_outputreport','id,job_id,manufacturer_id')]


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table,name,columns in KEYS:sql(f'ALTER TABLE "{table}" ADD CONSTRAINT {name} UNIQUE({columns})')
    for name,suffix,columns,parent,target in EXTRA:
        sql(f'ALTER TABLE "ManufacturingProduction_{name}" ADD CONSTRAINT prod_{name}_{suffix} FOREIGN KEY({columns}) REFERENCES "{parent}"({target}) DEFERRABLE INITIALLY DEFERRED')
    for name in ['job','material','operation','reservation','materialentry','operationentry','outputreport','event','attachment','numbersequence']:
        table=f'"ManufacturingProduction_{name}"'
        for column,parent in LINKS.get(name,[]):sql(f'ALTER TABLE {table} ADD CONSTRAINT prod_{name}_{column}_tenant FOREIGN KEY({column},manufacturer_id) REFERENCES "{parent}"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
        sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        read='public.zentro_can_access(manufacturer_id)';write='public.zentro_can_access(manufacturer_id,true)'
        sql(f'CREATE POLICY tenant_read ON {table} FOR SELECT USING ({read})')
        draft='EXISTS (SELECT 1 FROM "ManufacturingProduction_job" j WHERE j.id=job_id AND j.status=\'draft\')'
        progress='EXISTS (SELECT 1 FROM "ManufacturingProduction_job" j WHERE j.id=job_id AND j.status=\'in_progress\')'
        active='EXISTS (SELECT 1 FROM "ManufacturingProduction_job" j WHERE j.id=job_id AND j.status IN (\'released\',\'in_progress\'))'
        insert=write
        if name in ['material','operation']:insert+=f' AND {draft}'
        if name in ['operationentry','outputreport']:insert+=f' AND {progress}'
        if name=='materialentry':insert+=f" AND {active} AND current_setting('zentro.stock_posting',true)='on'"
        if name=='reservation':insert+=" AND current_setting('zentro.stock_posting',true)='on'"
        actor={'job':'created_by_id','reservation':'created_by_id','materialentry':'actor_id','operationentry':'actor_id','event':'actor_id','attachment':'uploaded_by_id','outputreport':'created_by_id'}.get(name)
        if actor:insert+=f" AND {actor}::text=current_setting('zentro.user_id',true)"
        sql(f'CREATE POLICY tenant_insert ON {table} FOR INSERT WITH CHECK ({insert})')
        if name in ['job','material','operation','reservation','outputreport','numbersequence']:
            update=write
            if name=='material':update+=f' AND {draft}'
            if name=='reservation':update+=" AND current_setting('zentro.stock_posting',true)='on'"
            if name=='outputreport':update+=f' AND {progress}'
            sql(f'CREATE POLICY tenant_update ON {table} FOR UPDATE USING ({update}) WITH CHECK ({update})')
        if name=='operation':sql(f'CREATE POLICY tenant_delete ON {table} FOR DELETE USING ({write} AND {draft})')
    sql('''CREATE FUNCTION public.zentro_production_job_freeze() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE ignored text[];
    BEGIN
      IF NOT (CASE OLD.status
        WHEN 'draft' THEN NEW.status IN ('draft','submitted','cancelled')
        WHEN 'submitted' THEN NEW.status IN ('submitted','approved','rejected','draft','cancelled')
        WHEN 'approved' THEN NEW.status IN ('approved','released','draft','cancelled')
        WHEN 'released' THEN NEW.status IN ('released','in_progress','cancelled')
        WHEN 'in_progress' THEN NEW.status IN ('in_progress','completed','cancelled')
        WHEN 'completed' THEN NEW.status IN ('completed','closed')
        WHEN 'closed' THEN NEW.status='closed'
        WHEN 'rejected' THEN NEW.status IN ('rejected','draft','cancelled')
        WHEN 'cancelled' THEN NEW.status='cancelled'
        ELSE false END) THEN RAISE EXCEPTION 'Invalid production state transition'; END IF;
      ignored:=ARRAY['status','version','updated_at'];
      IF NEW.status IN ('completed','closed') THEN ignored:=ignored||ARRAY['completion_notes']; END IF;
      IF OLD.status<>'draft' AND (to_jsonb(NEW)-ignored) IS DISTINCT FROM (to_jsonb(OLD)-ignored) THEN RAISE EXCEPTION 'Released production plan is immutable'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER production_job_freeze BEFORE UPDATE ON "ManufacturingProduction_job" FOR EACH ROW EXECUTE FUNCTION public.zentro_production_job_freeze()')
    sql('''CREATE FUNCTION public.zentro_production_operation_freeze() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE current_status text;
    BEGIN
      SELECT status INTO current_status FROM "ManufacturingProduction_job" WHERE id=OLD.job_id;
      IF current_status<>'draft' AND (to_jsonb(NEW)-ARRAY['assignee_id']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['assignee_id']) THEN RAISE EXCEPTION 'Released operation definition is immutable'; END IF;
      IF current_status IN ('completed','closed','cancelled') THEN RAISE EXCEPTION 'Job is closed for assignment changes'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER production_operation_freeze BEFORE UPDATE ON "ManufacturingProduction_operation" FOR EACH ROW EXECUTE FUNCTION public.zentro_production_operation_freeze()')
    sql('''CREATE FUNCTION public.zentro_production_reservation_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE stock_item bigint; material_item bigint; current_status text;
    BEGIN
      IF current_setting('zentro.stock_posting',true) IS DISTINCT FROM 'on' THEN RAISE EXCEPTION 'Use atomic material allocation'; END IF;
      SELECT item_id INTO stock_item FROM "ManufacturingSupply_balance" WHERE id=NEW.balance_id;
      SELECT m.item_id,j.status INTO material_item,current_status FROM "ManufacturingProduction_material" m JOIN "ManufacturingProduction_job" j ON j.id=m.job_id WHERE m.id=NEW.material_id;
      IF stock_item IS DISTINCT FROM material_item OR current_status NOT IN ('released','in_progress') THEN RAISE EXCEPTION 'Reservation must match an open production component'; END IF;
      IF TG_OP='UPDATE' AND (to_jsonb(NEW)-ARRAY['remaining']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['remaining']) THEN RAISE EXCEPTION 'Reservation identity is immutable'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER production_reservation_guard BEFORE INSERT OR UPDATE ON "ManufacturingProduction_reservation" FOR EACH ROW EXECUTE FUNCTION public.zentro_production_reservation_guard()')
    sql('''CREATE FUNCTION public.zentro_production_output_freeze() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF OLD.status IN ('posted','cancelled') THEN RAISE EXCEPTION 'Output disposition is immutable'; END IF;
      IF NOT (OLD.status='pending' AND NEW.status IN ('inspected','cancelled') OR OLD.status='inspected' AND NEW.status IN ('posted','cancelled')) THEN RAISE EXCEPTION 'Invalid quality state transition'; END IF;
      IF (to_jsonb(NEW)-ARRAY['status','accepted_quantity','scrap_quantity','rework_quantity','inspection_notes','inspected_by_id','inspected_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','accepted_quantity','scrap_quantity','rework_quantity','inspection_notes','inspected_by_id','inspected_at']) THEN RAISE EXCEPTION 'Reported output identity is immutable'; END IF;
      IF NEW.status='inspected' AND NEW.inspected_by_id::text IS DISTINCT FROM current_setting('zentro.user_id',true) THEN RAISE EXCEPTION 'Inspector must match current actor'; END IF;
      IF OLD.status='inspected' AND (to_jsonb(NEW)-ARRAY['status']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status']) THEN RAISE EXCEPTION 'Reviewed quality values are immutable'; END IF;
      IF NEW.status='posted' AND NEW.accepted_quantity>0 AND NOT EXISTS (
        SELECT 1 FROM "ManufacturingSupply_movement" mv JOIN "ManufacturingSupply_balance" b ON b.id=mv.balance_id JOIN "ManufacturingProduction_job" j ON j.id=NEW.job_id
        WHERE mv.manufacturer_id=NEW.manufacturer_id AND mv.source_key='production:'||NEW.job_id::text||':output:'||NEW.id::text
          AND mv.quantity=NEW.accepted_quantity AND b.item_id=j.output_item_id AND b.location_id=NEW.location_id AND b.lot=NEW.lot
      ) THEN RAISE EXCEPTION 'Accepted output requires matching finished-stock movement'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER production_output_freeze BEFORE UPDATE ON "ManufacturingProduction_outputreport" FOR EACH ROW EXECUTE FUNCTION public.zentro_production_output_freeze()')


def disable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table,suffix in [('job','job_freeze'),('operation','operation_freeze'),('reservation','reservation_guard'),('outputreport','output_freeze')]:
        sql(f'DROP TRIGGER production_{suffix} ON "ManufacturingProduction_{table}"');sql(f'DROP FUNCTION public.zentro_production_{suffix}()')
    for name,suffix,columns,parent,target in EXTRA:sql(f'ALTER TABLE "ManufacturingProduction_{name}" DROP CONSTRAINT prod_{name}_{suffix}')
    for name in ['job','material','operation','reservation','materialentry','operationentry','outputreport','event','attachment','numbersequence']:
        table=f'"ManufacturingProduction_{name}"'
        for policy in ['tenant_read','tenant_insert','tenant_update','tenant_delete']:sql(f'DROP POLICY IF EXISTS {policy} ON {table}')
        sql(f'ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY');sql(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')
        for column,parent in LINKS.get(name,[]):sql(f'ALTER TABLE {table} DROP CONSTRAINT prod_{name}_{column}_tenant')
    for table,name,columns in reversed(KEYS):sql(f'ALTER TABLE "{table}" DROP CONSTRAINT {name}')


class Migration(migrations.Migration):
    dependencies=[('ManufacturingProduction','0001_initial')]
    operations=[migrations.RunPython(enable,disable)]
