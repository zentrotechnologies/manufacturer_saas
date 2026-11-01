from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql': return
    sql=schema_editor.execute
    for table,name in [('ManufacturingMasters_item','engineering_item_key'),('Commercial_line','engineering_salesline_key'),('ManufacturingEngineering_package','engineering_package_key')]:
        sql(f'ALTER TABLE "{table}" ADD CONSTRAINT {name} UNIQUE(id,manufacturer_id)')
    links={
        'package':[('output_item_id','ManufacturingMasters_item'),('order_line_id','Commercial_line'),('revision_of_id','ManufacturingEngineering_package'),('template_id','ManufacturingEngineering_package')],
        'bomline':[('package_id','ManufacturingEngineering_package'),('item_id','ManufacturingMasters_item'),('child_bom_id','ManufacturingEngineering_package')],
        'drawing':[('package_id','ManufacturingEngineering_package')],
        'event':[('package_id','ManufacturingEngineering_package')],
    }
    for name in ['package','bomline','drawing','event','numbersequence']:
        table=f'"ManufacturingEngineering_{name}"'
        for column,parent in links.get(name,[]):
            sql(f'ALTER TABLE {table} ADD CONSTRAINT engineering_{name}_{column}_tenant FOREIGN KEY ({column},manufacturer_id) REFERENCES "{parent}"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
        sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        read='public.zentro_can_access(manufacturer_id)';write='public.zentro_can_access(manufacturer_id,true)'
        sql(f'CREATE POLICY tenant_read ON {table} FOR SELECT USING ({read})')
        if name=='event': write+=" AND actor_id::text=current_setting('zentro.user_id',true)"
        if name=='package': insert=write+" AND created_by_id::text=current_setting('zentro.user_id',true)"
        elif name=='drawing': insert=write+" AND uploaded_by_id::text=current_setting('zentro.user_id',true) AND EXISTS (SELECT 1 FROM \"ManufacturingEngineering_package\" p WHERE p.id=package_id AND p.manufacturer_id=\"ManufacturingEngineering_drawing\".manufacturer_id AND (p.status='draft' AND \"ManufacturingEngineering_drawing\".kind='drawing' OR p.status='approved' AND \"ManufacturingEngineering_drawing\".kind='evidence'))"
        elif name=='bomline':
            write+=' AND EXISTS (SELECT 1 FROM "ManufacturingEngineering_package" p WHERE p.id=package_id AND p.manufacturer_id="ManufacturingEngineering_bomline".manufacturer_id AND p.status=\'draft\')'
            insert=write
        else: insert=write
        sql(f'CREATE POLICY tenant_insert ON {table} FOR INSERT WITH CHECK ({insert})')
        if name!='event': sql(f'CREATE POLICY tenant_update ON {table} FOR UPDATE USING ({write}) WITH CHECK ({write})')
        if name=='bomline': sql(f'CREATE POLICY tenant_delete ON {table} FOR DELETE USING ({write})')
    sql('''CREATE FUNCTION public.zentro_engineering_freeze() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE ignored text[];
    BEGIN
      IF NOT (CASE OLD.status
        WHEN 'draft' THEN NEW.status IN ('draft','submitted','cancelled')
        WHEN 'submitted' THEN NEW.status IN ('submitted','approved','rejected','draft','cancelled')
        WHEN 'approved' THEN NEW.status IN ('approved','customer_approved','released','draft','cancelled')
        WHEN 'customer_approved' THEN NEW.status IN ('customer_approved','released','draft','cancelled')
        WHEN 'rejected' THEN NEW.status IN ('rejected','draft','cancelled')
        WHEN 'released' THEN NEW.status IN ('released','superseded')
        WHEN 'superseded' THEN NEW.status='superseded'
        WHEN 'cancelled' THEN NEW.status='cancelled'
        ELSE false END) THEN RAISE EXCEPTION 'Invalid engineering state transition'; END IF;
      ignored := ARRAY['status','version','updated_at'];
      IF OLD.status NOT IN ('released','superseded','cancelled') THEN
        ignored := ignored || ARRAY['customer_approval_reference','release_notes'];
      END IF;
      IF OLD.status <> 'draft' AND (to_jsonb(NEW)-ignored) IS DISTINCT FROM (to_jsonb(OLD)-ignored) THEN
        RAISE EXCEPTION 'Engineering package content is locked outside draft';
      END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER engineering_freeze BEFORE UPDATE ON "ManufacturingEngineering_package" FOR EACH ROW EXECUTE FUNCTION public.zentro_engineering_freeze()')
    sql('''CREATE FUNCTION public.zentro_engineering_file_freeze() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF (to_jsonb(NEW)-ARRAY['withdrawn','withdrawal_reason']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['withdrawn','withdrawal_reason']) OR OLD.withdrawn OR NOT NEW.withdrawn
         OR EXISTS(SELECT 1 FROM "ManufacturingEngineering_package" p WHERE p.id=OLD.package_id AND p.status IN ('released','superseded','cancelled')) THEN
        RAISE EXCEPTION 'Engineering file is immutable; withdraw within an editable package';
      END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER engineering_file_freeze BEFORE UPDATE ON "ManufacturingEngineering_drawing" FOR EACH ROW EXECUTE FUNCTION public.zentro_engineering_file_freeze()')


def disable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql': return
    sql=schema_editor.execute
    sql('DROP TRIGGER engineering_freeze ON "ManufacturingEngineering_package"')
    sql('DROP FUNCTION public.zentro_engineering_freeze()')
    sql('DROP TRIGGER engineering_file_freeze ON "ManufacturingEngineering_drawing"')
    sql('DROP FUNCTION public.zentro_engineering_file_freeze()')
    links={'package':['output_item_id','order_line_id','revision_of_id','template_id'],'bomline':['package_id','item_id','child_bom_id'],'drawing':['package_id'],'event':['package_id']}
    for name in ['package','bomline','drawing','event','numbersequence']:
        table=f'"ManufacturingEngineering_{name}"'
        for policy in ['tenant_read','tenant_insert','tenant_update','tenant_delete']: sql(f'DROP POLICY IF EXISTS {policy} ON {table}')
        sql(f'ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY');sql(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')
        for column in links.get(name,[]): sql(f'ALTER TABLE {table} DROP CONSTRAINT engineering_{name}_{column}_tenant')
    for table,name in [('ManufacturingMasters_item','engineering_item_key'),('Commercial_line','engineering_salesline_key'),('ManufacturingEngineering_package','engineering_package_key')]:
        sql(f'ALTER TABLE "{table}" DROP CONSTRAINT {name}')


class Migration(migrations.Migration):
    dependencies=[('ManufacturingEngineering','0001_initial'),('ManufacturingMasters','0002_tenant_security'),('Commercial','0003_document_commercial_valid_kind_and_more')]
    operations=[migrations.RunPython(enable,disable)]
