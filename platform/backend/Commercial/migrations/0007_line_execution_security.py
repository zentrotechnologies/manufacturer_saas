from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    sql("""ALTER TABLE "Commercial_line" ADD CONSTRAINT commercial_line_route CHECK (fulfilment_route IN ('manufactured','purchased','service') AND (fulfilment_route='manufactured' OR item_id IS NOT NULL))""")
    sql('ALTER TABLE "Commercial_line" ADD CONSTRAINT commercial_line_item_tenant FOREIGN KEY(item_id,manufacturer_id) REFERENCES "ManufacturingMasters_item"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql("""CREATE FUNCTION public.zentro_sales_line_route_guard() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE kind text;route text;u text;doc_status text;
    BEGIN
      IF TG_OP='UPDATE' THEN
        SELECT status INTO doc_status FROM "Commercial_document" WHERE id=OLD.document_id;
        IF doc_status<>'draft' AND (NEW.item_id,NEW.fulfilment_route) IS DISTINCT FROM (OLD.item_id,OLD.fulfilment_route) THEN RAISE EXCEPTION 'Submitted fulfilment identity is frozen'; END IF;
      END IF;
      IF NEW.item_id IS NOT NULL THEN
        SELECT item_type,supply_route,unit INTO kind,route,u FROM "ManufacturingMasters_item" WHERE id=NEW.item_id AND manufacturer_id=NEW.manufacturer_id AND active;
        IF kind IS NULL OR replace(replace(NEW.unit,'SQM','M2'),'LITRE','L') IS DISTINCT FROM u THEN RAISE EXCEPTION 'Choose an active matching master with the same base unit'; END IF;
        IF (NEW.fulfilment_route='service' AND kind<>'service') OR (NEW.fulfilment_route<>'service' AND kind='service') OR (NEW.fulfilment_route='manufactured' AND route NOT IN ('make','mixed')) OR (NEW.fulfilment_route='purchased' AND route NOT IN ('buy','mixed')) THEN RAISE EXCEPTION 'Sales fulfilment route does not match master'; END IF;
      END IF;
      RETURN NEW;
    END $$""")
    sql('CREATE TRIGGER sales_line_route_guard BEFORE INSERT OR UPDATE ON "Commercial_line" FOR EACH ROW EXECUTE FUNCTION public.zentro_sales_line_route_guard()')


def disable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    for command in ['DROP TRIGGER sales_line_route_guard ON "Commercial_line"','DROP FUNCTION public.zentro_sales_line_route_guard()','ALTER TABLE "Commercial_line" DROP CONSTRAINT commercial_line_item_tenant','ALTER TABLE "Commercial_line" DROP CONSTRAINT commercial_line_route']:schema_editor.execute(command)

class Migration(migrations.Migration):
    dependencies=[('Commercial','0006_line_fulfilment_route_line_item')]
    operations=[migrations.RunPython(enable,disable)]
