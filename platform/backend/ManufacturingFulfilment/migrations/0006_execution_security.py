"""Purchased-stock packing and append-only tenant-bound service acceptance."""
from importlib import import_module
from django.db import migrations


def enable(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql': return
    sql=schema_editor.execute
    old=import_module('ManufacturingFulfilment.migrations.0004_shipping_security').LINE_GUARD
    guard=old.replace('lost numeric;', 'lost numeric;sale_route text;sale_item bigint;sale_unit text;stock_unit text;')
    guard=guard.replace('SELECT document_id INTO line_order FROM "Commercial_line"', 'SELECT document_id,fulfilment_route,item_id,unit INTO line_order,sale_route,sale_item,sale_unit FROM "Commercial_line"')
    needle="IF order_id IS DISTINCT FROM line_order OR stock_item IS DISTINCT FROM output_item OR stock_lot IS DISTINCT FROM output_lot THEN RAISE EXCEPTION 'Packing source, order and stock must match'; END IF;"
    replacement="""IF order_id IS DISTINCT FROM line_order OR sale_route='service' THEN RAISE EXCEPTION 'Choose a physical line from this order'; END IF;
 IF sale_route='purchased' THEN
   SELECT unit INTO stock_unit FROM "ManufacturingMasters_item" WHERE id=stock_item AND item_type<>'service' AND supply_route IN ('buy','mixed');
   IF NEW.output_id IS NOT NULL OR sale_item IS NULL OR stock_item IS DISTINCT FROM sale_item OR sale_unit IS DISTINCT FROM stock_unit THEN RAISE EXCEPTION 'Purchased packing must match the linked physical master and unit'; END IF;
 ELSE
   IF NEW.output_id IS NULL OR stock_item IS DISTINCT FROM output_item OR stock_lot IS DISTINCT FROM output_lot THEN RAISE EXCEPTION 'Manufactured packing requires matching production output'; END IF;
 END IF;"""
    assert needle in guard
    sql(guard.replace(needle,replacement))
    table='"ManufacturingFulfilment_serviceacceptance"'
    for column,parent in [('order_line_id','Commercial_line'),('reversal_of_id','ManufacturingFulfilment_serviceacceptance')]:
        sql(f'ALTER TABLE {table} ADD CONSTRAINT service_{column}_tenant FOREIGN KEY ({column},manufacturer_id) REFERENCES "{parent}"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
    sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
    sql(f'CREATE POLICY service_read ON {table} FOR SELECT USING (public.zentro_can_access(manufacturer_id))')
    sql(f"CREATE POLICY service_insert ON {table} FOR INSERT WITH CHECK (public.zentro_operational_write(manufacturer_id) AND actor_id::text=current_setting('zentro.user_id',true))")
    sql("""CREATE FUNCTION public.zentro_service_acceptance_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE route text; ordered numeric; received numeric; reversed numeric; source_line bigint; source_qty numeric; source_reversal bigint; source_time timestamptz; doc_status text; doc_date date;
    BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Service acceptances are immutable; record an evidenced reversal'; END IF;
      PERFORM id FROM core_manufacturer WHERE id=NEW.manufacturer_id FOR UPDATE;
      SELECT l.fulfilment_route,l.quantity,d.status,d.document_date INTO route,ordered,doc_status,doc_date
        FROM "Commercial_line" l JOIN "Commercial_document" d ON d.id=l.document_id
        WHERE l.id=NEW.order_line_id AND l.manufacturer_id=NEW.manufacturer_id AND d.kind='sales_order';
      IF route IS DISTINCT FROM 'service' OR doc_status IS DISTINCT FROM 'confirmed' OR NEW.occurred_at>clock_timestamp() OR (NEW.occurred_at AT TIME ZONE 'Asia/Kolkata')::date<doc_date
        OR length(trim(NEW.reference))=0 OR length(trim(NEW.customer_name))=0 OR length(trim(NEW.notes))<10 OR length(NEW.file)=0 THEN RAISE EXCEPTION 'Confirmed service line, actual acceptance time and customer evidence are required'; END IF;
      IF NEW.reversal_of_id IS NOT NULL THEN
        SELECT order_line_id,quantity,reversal_of_id,occurred_at INTO source_line,source_qty,source_reversal,source_time FROM "ManufacturingFulfilment_serviceacceptance" WHERE id=NEW.reversal_of_id AND manufacturer_id=NEW.manufacturer_id;
        IF source_line IS DISTINCT FROM NEW.order_line_id OR source_reversal IS NOT NULL OR NEW.quantity IS DISTINCT FROM source_qty OR NEW.occurred_at<source_time THEN RAISE EXCEPTION 'Reversal must exactly match an acceptance of the same service'; END IF;
      ELSE
        SELECT coalesce(sum(quantity) FILTER (WHERE reversal_of_id IS NULL),0),coalesce(sum(quantity) FILTER (WHERE reversal_of_id IS NOT NULL),0) INTO received,reversed FROM "ManufacturingFulfilment_serviceacceptance" WHERE order_line_id=NEW.order_line_id AND manufacturer_id=NEW.manufacturer_id;
        IF received-reversed+NEW.quantity>ordered THEN RAISE EXCEPTION 'Service acceptance exceeds order quantity'; END IF;
      END IF;
      RETURN NEW;
    END $$""")
    sql(f'CREATE TRIGGER service_acceptance_guard BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION public.zentro_service_acceptance_guard()')
    sql("""DO $$ DECLARE runtime text; BEGIN
      FOREACH runtime IN ARRAY ARRAY['zentro_manufacturer_app','manufacturer_app'] LOOP
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname=runtime) THEN
          EXECUTE format('GRANT SELECT,INSERT ON "ManufacturingFulfilment_serviceacceptance" TO %%I',runtime);
          EXECUTE format('GRANT USAGE ON SEQUENCE "ManufacturingFulfilment_serviceacceptance_id_seq" TO %%I',runtime);
        END IF;
      END LOOP;
    END $$""")


def disable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    sql(import_module('ManufacturingFulfilment.migrations.0004_shipping_security').LINE_GUARD)
    table='"ManufacturingFulfilment_serviceacceptance"'
    sql(f'DROP TRIGGER service_acceptance_guard ON {table}')
    sql('DROP FUNCTION public.zentro_service_acceptance_guard()')
    for name in ['service_read','service_insert']:sql(f'DROP POLICY {name} ON {table}')
    for column in ['order_line_id','reversal_of_id']:sql(f'ALTER TABLE {table} DROP CONSTRAINT service_{column}_tenant')
    sql(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')

class Migration(migrations.Migration):
    dependencies=[('ManufacturingFulfilment','0005_alter_packline_output_serviceacceptance')]
    operations=[migrations.RunPython(enable,disable)]

