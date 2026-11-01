from django.db import migrations

NAMES=['shipment','shipmentevent','shipmentattachment','transitevent','deliveryreceipt','deliveryline','returnreceipt','transitloss']
PARENTS={
'shipment':[('order_id','Commercial_document')],
'shipmentevent':[('shipment_id','ManufacturingFulfilment_shipment')],
'shipmentattachment':[('shipment_id','ManufacturingFulfilment_shipment')],
'transitevent':[('shipment_id','ManufacturingFulfilment_shipment')],
'deliveryreceipt':[('shipment_id','ManufacturingFulfilment_shipment'),('proof_id','ManufacturingFulfilment_shipmentattachment')],
'deliveryline':[('receipt_id','ManufacturingFulfilment_deliveryreceipt'),('pack_line_id','ManufacturingFulfilment_packline')],
'returnreceipt':[('shipment_id','ManufacturingFulfilment_shipment'),('delivery_line_id','ManufacturingFulfilment_deliveryline'),('proof_id','ManufacturingFulfilment_shipmentattachment'),('location_id','ManufacturingSupply_location')],
'transitloss':[('shipment_id','ManufacturingFulfilment_shipment'),('pack_line_id','ManufacturingFulfilment_packline'),('proof_id','ManufacturingFulfilment_shipmentattachment')]}
KEYS=['shipment','shipmentattachment','deliveryreceipt','deliveryline']

PACK_FREEZE=r'''
CREATE OR REPLACE FUNCTION public.zentro_packing_freeze() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE old_ship text;new_ship text;new_order bigint;
BEGIN
 IF (NEW.manufacturer_id,NEW.order_id,NEW.reference,NEW.client_request_id,NEW.request_hash,NEW.order_snapshot,NEW.created_by_id,NEW.created_at)
 IS DISTINCT FROM (OLD.manufacturer_id,OLD.order_id,OLD.reference,OLD.client_request_id,OLD.request_hash,OLD.order_snapshot,OLD.created_by_id,OLD.created_at)
 THEN RAISE EXCEPTION 'Packing source identity is immutable'; END IF;
 IF NOT (CASE OLD.status WHEN 'draft' THEN NEW.status IN ('draft','submitted','cancelled') WHEN 'submitted' THEN NEW.status IN ('submitted','draft','packed','rejected','cancelled')
 WHEN 'packed' THEN NEW.status IN ('packed','draft','dispatched') WHEN 'dispatched' THEN NEW.status='dispatched'
 WHEN 'rejected' THEN NEW.status IN ('rejected','draft','cancelled') WHEN 'cancelled' THEN NEW.status='cancelled' ELSE false END)
 THEN RAISE EXCEPTION 'Invalid packing state transition'; END IF;
 IF OLD.status<>'draft' AND (to_jsonb(NEW)-ARRAY['status','version','updated_at','packed_at','shipment_id']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','updated_at','packed_at','shipment_id'])
 THEN RAISE EXCEPTION 'Submitted package contents are frozen'; END IF;
 IF NEW.shipment_id IS DISTINCT FROM OLD.shipment_id THEN
   IF OLD.status<>'packed' OR NEW.status<>'packed' THEN RAISE EXCEPTION 'Assign only packed goods'; END IF;
   IF OLD.shipment_id IS NOT NULL THEN SELECT status INTO old_ship FROM "ManufacturingFulfilment_shipment" WHERE id=OLD.shipment_id;
     IF old_ship NOT IN ('draft','cancelled') THEN RAISE EXCEPTION 'Package belongs to a reviewed shipment'; END IF;
   END IF;
   IF NEW.shipment_id IS NOT NULL THEN SELECT status,order_id INTO new_ship,new_order FROM "ManufacturingFulfilment_shipment" WHERE id=NEW.shipment_id;
     IF new_ship IS DISTINCT FROM 'draft' OR new_order IS DISTINCT FROM NEW.order_id THEN RAISE EXCEPTION 'Shipment must be a draft for the same order'; END IF;
   END IF;
 END IF;
 IF NEW.status='draft' AND NEW.shipment_id IS NOT NULL THEN RAISE EXCEPTION 'Remove shipment assignment before unpacking'; END IF;
 IF NEW.status='packed' AND (NEW.packed_at IS NULL OR NOT EXISTS (SELECT 1 FROM "ManufacturingFulfilment_packline" WHERE pack_id=NEW.id)
   OR EXISTS (SELECT 1 FROM "ManufacturingFulfilment_packline" WHERE pack_id=NEW.id AND held_quantity<>quantity)) THEN RAISE EXCEPTION 'Packed goods need complete holds'; END IF;
 IF NEW.status IN ('draft','cancelled','submitted','rejected','dispatched') AND EXISTS (SELECT 1 FROM "ManufacturingFulfilment_packline" WHERE pack_id=NEW.id AND held_quantity<>0)
 THEN RAISE EXCEPTION 'Release stock holds atomically'; END IF;
 IF NEW.status='dispatched' THEN
   IF NEW.shipment_id IS NULL OR NOT EXISTS (SELECT 1 FROM "ManufacturingFulfilment_shipment" WHERE id=NEW.shipment_id AND status IN ('approved','dispatched','in_transit','exception','delivered','closed'))
   OR EXISTS (SELECT 1 FROM "ManufacturingFulfilment_packline" l WHERE l.pack_id=NEW.id AND NOT EXISTS
      (SELECT 1 FROM "ManufacturingSupply_movement" m WHERE m.manufacturer_id=NEW.manufacturer_id AND m.source_key='dispatch:'||NEW.shipment_id||':line:'||l.id AND m.balance_id=l.balance_id AND m.quantity=-l.quantity))
   THEN RAISE EXCEPTION 'Dispatched package requires its shipment and posted stock movements'; END IF;
 END IF;
 IF OLD.status=NEW.status AND NEW.packed_at IS DISTINCT FROM OLD.packed_at THEN RAISE EXCEPTION 'Invalid packing date change'; END IF;
 RETURN NEW;
END $$
'''

LINE_GUARD=r'''
CREATE OR REPLACE FUNCTION public.zentro_packing_line_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE current_status text;order_id bigint;line_order bigint;output_item bigint;output_lot text;stock_item bigint;stock_lot text;returned_good numeric;returned_scrap numeric;lost numeric;
BEGIN
 SELECT p.status,p.order_id INTO current_status,order_id FROM "ManufacturingFulfilment_pack" p WHERE p.id=NEW.pack_id;
 SELECT document_id INTO line_order FROM "Commercial_line" WHERE id=NEW.order_line_id;
 SELECT j.output_item_id,o.lot INTO output_item,output_lot FROM "ManufacturingProduction_outputreport" o JOIN "ManufacturingProduction_job" j ON j.id=o.job_id WHERE o.id=NEW.output_id;
 SELECT item_id,lot INTO stock_item,stock_lot FROM "ManufacturingSupply_balance" WHERE id=NEW.balance_id;
 IF order_id IS DISTINCT FROM line_order OR stock_item IS DISTINCT FROM output_item OR stock_lot IS DISTINCT FROM output_lot THEN RAISE EXCEPTION 'Packing source, order and stock must match'; END IF;
 IF TG_OP='INSERT' THEN
   IF current_status<>'draft' OR NEW.held_quantity<>0 OR NEW.order_reopened_quantity<>0 OR NEW.output_reusable_quantity<>0 THEN RAISE EXCEPTION 'Add unreserved draft contents only'; END IF;
 ELSIF current_status='draft' THEN
   IF NEW.held_quantity<>0 OR OLD.held_quantity<>0 OR NEW.order_reopened_quantity<>0 OR NEW.output_reusable_quantity<>0 THEN RAISE EXCEPTION 'Draft contents cannot hold or return stock'; END IF;
 ELSE
   IF current_setting('zentro.stock_posting',true) IS DISTINCT FROM 'on' THEN RAISE EXCEPTION 'Use controlled stock actions'; END IF;
   IF current_status IN ('submitted','packed') THEN
     IF (to_jsonb(NEW)-ARRAY['held_quantity']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['held_quantity']) THEN RAISE EXCEPTION 'Only stock holds may change'; END IF;
   ELSIF current_status='dispatched' THEN
     IF (to_jsonb(NEW)-ARRAY['order_reopened_quantity','output_reusable_quantity']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['order_reopened_quantity','output_reusable_quantity']) THEN RAISE EXCEPTION 'Dispatched contents are immutable'; END IF;
     SELECT coalesce(sum(r.accepted_quantity),0),coalesce(sum(r.scrap_quantity),0) INTO returned_good,returned_scrap FROM "ManufacturingFulfilment_returnreceipt" r JOIN "ManufacturingFulfilment_deliveryline" d ON d.id=r.delivery_line_id WHERE d.pack_line_id=NEW.id;
     SELECT coalesce(sum(quantity),0) INTO lost FROM "ManufacturingFulfilment_transitloss" WHERE pack_line_id=NEW.id;
     IF NEW.order_reopened_quantity<>returned_good+returned_scrap+lost OR NEW.output_reusable_quantity<>returned_good THEN RAISE EXCEPTION 'Reopened demand must match inspected returns or evidenced loss'; END IF;
   ELSE RAISE EXCEPTION 'Package is closed for stock changes'; END IF;
 END IF;
 RETURN NEW;
END $$
'''

SHIP_FREEZE=r'''
CREATE FUNCTION public.zentro_shipment_freeze() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (NEW.manufacturer_id,NEW.order_id,NEW.reference,NEW.client_request_id,NEW.request_hash,NEW.order_snapshot,NEW.created_by_id,NEW.created_at)
 IS DISTINCT FROM (OLD.manufacturer_id,OLD.order_id,OLD.reference,OLD.client_request_id,OLD.request_hash,OLD.order_snapshot,OLD.created_by_id,OLD.created_at) THEN RAISE EXCEPTION 'Shipment source identity is immutable'; END IF;
 IF NOT (CASE OLD.status WHEN 'draft' THEN NEW.status IN ('draft','submitted','cancelled') WHEN 'submitted' THEN NEW.status IN ('submitted','approved','draft','rejected','cancelled')
 WHEN 'approved' THEN NEW.status IN ('approved','draft','dispatched','cancelled') WHEN 'dispatched' THEN NEW.status IN ('dispatched','in_transit','exception','delivered')
 WHEN 'in_transit' THEN NEW.status IN ('in_transit','exception','delivered') WHEN 'exception' THEN NEW.status IN ('exception','in_transit','delivered','closed')
 WHEN 'delivered' THEN NEW.status IN ('delivered','closed') WHEN 'closed' THEN NEW.status='closed' WHEN 'cancelled' THEN NEW.status='cancelled' WHEN 'rejected' THEN NEW.status IN ('rejected','draft','cancelled') ELSE false END)
 THEN RAISE EXCEPTION 'Invalid shipment transition'; END IF;
 IF OLD.status<>'draft' AND (to_jsonb(NEW)-ARRAY['status','version','updated_at','dispatched_at','delivered_at']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','updated_at','dispatched_at','delivered_at']) THEN RAISE EXCEPTION 'Reviewed shipment details are frozen'; END IF;
 IF NEW.dispatched_at IS DISTINCT FROM OLD.dispatched_at AND NOT (OLD.status='approved' AND NEW.status='dispatched' AND OLD.dispatched_at IS NULL) THEN RAISE EXCEPTION 'Invalid dispatch date change'; END IF;
 IF NEW.delivered_at IS DISTINCT FROM OLD.delivered_at AND NOT (NEW.status='delivered' AND OLD.delivered_at IS NULL) THEN RAISE EXCEPTION 'Invalid delivery date change'; END IF;
 IF NEW.status IN ('dispatched','in_transit','exception','delivered','closed') AND (NEW.dispatched_at IS NULL OR NOT EXISTS (SELECT 1 FROM "ManufacturingFulfilment_pack" WHERE shipment_id=NEW.id)
 OR EXISTS (SELECT 1 FROM "ManufacturingFulfilment_pack" WHERE shipment_id=NEW.id AND status<>'dispatched')) THEN RAISE EXCEPTION 'Shipment requires dispatched packages'; END IF;
 IF NEW.status='delivered' AND (NEW.delivered_at IS NULL OR EXISTS (SELECT 1 FROM "ManufacturingFulfilment_packline" l JOIN "ManufacturingFulfilment_pack" p ON p.id=l.pack_id WHERE p.shipment_id=NEW.id AND l.quantity<>(SELECT coalesce(sum(accepted_quantity),0) FROM "ManufacturingFulfilment_deliveryline" WHERE pack_line_id=l.id))) THEN RAISE EXCEPTION 'Delivery requires all quantities accepted'; END IF;
 IF NEW.status='closed' AND EXISTS (SELECT 1 FROM "ManufacturingFulfilment_packline" l JOIN "ManufacturingFulfilment_pack" p ON p.id=l.pack_id WHERE p.shipment_id=NEW.id AND
 (l.quantity<>(SELECT coalesce(sum(d.accepted_quantity+d.damaged_quantity+d.refused_quantity),0) FROM "ManufacturingFulfilment_deliveryline" d WHERE d.pack_line_id=l.id)+(SELECT coalesce(sum(x.quantity),0) FROM "ManufacturingFulfilment_transitloss" x WHERE x.pack_line_id=l.id)
 OR (SELECT coalesce(sum(d.damaged_quantity+d.refused_quantity),0) FROM "ManufacturingFulfilment_deliveryline" d WHERE d.pack_line_id=l.id)<>(SELECT coalesce(sum(r.accepted_quantity+r.scrap_quantity),0) FROM "ManufacturingFulfilment_returnreceipt" r JOIN "ManufacturingFulfilment_deliveryline" d ON d.id=r.delivery_line_id WHERE d.pack_line_id=l.id))) THEN RAISE EXCEPTION 'Resolve outstanding delivery and returns before closing'; END IF;
 RETURN NEW;
END $$
'''

FACT_GUARD=r'''
CREATE FUNCTION public.zentro_shipment_fact_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE source_ship bigint;proof_ship bigint;proof_kind text;current_status text;
BEGIN
 IF TG_TABLE_NAME='ManufacturingFulfilment_deliveryline' THEN
   SELECT shipment_id INTO source_ship FROM "ManufacturingFulfilment_deliveryreceipt" WHERE id=NEW.receipt_id;
   IF source_ship IS DISTINCT FROM (SELECT p.shipment_id FROM "ManufacturingFulfilment_packline" l JOIN "ManufacturingFulfilment_pack" p ON p.id=l.pack_id WHERE l.id=NEW.pack_line_id) THEN RAISE EXCEPTION 'Delivery contents must belong to this shipment'; END IF;
 ELSE
   source_ship:=NEW.shipment_id;
   IF TG_TABLE_NAME IN ('ManufacturingFulfilment_deliveryreceipt','ManufacturingFulfilment_returnreceipt','ManufacturingFulfilment_transitloss') THEN
     SELECT shipment_id,kind INTO proof_ship,proof_kind FROM "ManufacturingFulfilment_shipmentattachment" WHERE id=NEW.proof_id;
     IF proof_ship IS DISTINCT FROM source_ship OR proof_kind IS DISTINCT FROM (CASE TG_TABLE_NAME WHEN 'ManufacturingFulfilment_deliveryreceipt' THEN 'delivery_evidence' WHEN 'ManufacturingFulfilment_returnreceipt' THEN 'return_inspection' ELSE 'carrier_claim' END) THEN RAISE EXCEPTION 'Evidence must match this shipment and action'; END IF;
   END IF;
   IF TG_TABLE_NAME='ManufacturingFulfilment_returnreceipt' THEN IF source_ship IS DISTINCT FROM (SELECT r.shipment_id FROM "ManufacturingFulfilment_deliveryline" l JOIN "ManufacturingFulfilment_deliveryreceipt" r ON r.id=l.receipt_id WHERE l.id=NEW.delivery_line_id) THEN RAISE EXCEPTION 'Return source belongs to another shipment'; END IF; END IF;
   IF TG_TABLE_NAME='ManufacturingFulfilment_transitloss' THEN IF source_ship IS DISTINCT FROM (SELECT p.shipment_id FROM "ManufacturingFulfilment_packline" l JOIN "ManufacturingFulfilment_pack" p ON p.id=l.pack_id WHERE l.id=NEW.pack_line_id) THEN RAISE EXCEPTION 'Loss source belongs to another shipment'; END IF; END IF;
 END IF;
 SELECT status INTO current_status FROM "ManufacturingFulfilment_shipment" WHERE id=source_ship;
 IF current_status NOT IN ('dispatched','in_transit','exception') THEN RAISE EXCEPTION 'Shipment is not open for logistics facts'; END IF;
 RETURN NEW;
END $$
'''


RECONCILE=r"""
CREATE FUNCTION public.zentro_shipping_reconcile() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE line_id bigint;line_qty numeric;handled numeric;lost numeric;returned_good numeric;returned_scrap numeric;reopened numeric;reusable numeric;source_exception numeric;received numeric;
BEGIN
 IF TG_TABLE_NAME='ManufacturingFulfilment_deliveryreceipt' THEN
   IF NOT EXISTS (SELECT 1 FROM public."ManufacturingFulfilment_deliveryline" WHERE receipt_id=NEW.id AND manufacturer_id=NEW.manufacturer_id) THEN RAISE EXCEPTION 'Delivery receipts require contents'; END IF;
   RETURN NEW;
 ELSIF TG_TABLE_NAME='ManufacturingFulfilment_returnreceipt' THEN
   SELECT pack_line_id,damaged_quantity+refused_quantity INTO line_id,source_exception FROM public."ManufacturingFulfilment_deliveryline" WHERE id=NEW.delivery_line_id AND manufacturer_id=NEW.manufacturer_id;
   SELECT coalesce(sum(accepted_quantity+scrap_quantity),0) INTO received FROM public."ManufacturingFulfilment_returnreceipt" WHERE delivery_line_id=NEW.delivery_line_id AND manufacturer_id=NEW.manufacturer_id;
   IF received>source_exception THEN RAISE EXCEPTION 'Inspected returns exceed refused or damaged delivery'; END IF;
   IF NEW.accepted_quantity>0 AND NOT EXISTS (SELECT 1 FROM public."ManufacturingSupply_movement" m JOIN public."ManufacturingSupply_balance" b ON b.id=m.balance_id JOIN public."ManufacturingFulfilment_packline" l ON l.id=line_id JOIN public."ManufacturingSupply_balance" original ON original.id=l.balance_id WHERE m.manufacturer_id=NEW.manufacturer_id AND m.source_key='shipment-return:'||NEW.shipment_id||':'||NEW.id AND m.quantity=NEW.accepted_quantity AND b.item_id=original.item_id AND b.lot=original.lot AND b.location_id=NEW.location_id) THEN RAISE EXCEPTION 'Accepted returns require their matching stock movement'; END IF;
 ELSE line_id:=NEW.pack_line_id;
 END IF;
 SELECT quantity,order_reopened_quantity,output_reusable_quantity INTO line_qty,reopened,reusable FROM public."ManufacturingFulfilment_packline" WHERE id=line_id AND manufacturer_id=NEW.manufacturer_id;
 SELECT coalesce(sum(accepted_quantity+damaged_quantity+refused_quantity),0) INTO handled FROM public."ManufacturingFulfilment_deliveryline" WHERE pack_line_id=line_id AND manufacturer_id=NEW.manufacturer_id;
 SELECT coalesce(sum(quantity),0) INTO lost FROM public."ManufacturingFulfilment_transitloss" WHERE pack_line_id=line_id AND manufacturer_id=NEW.manufacturer_id;
 SELECT coalesce(sum(r.accepted_quantity),0),coalesce(sum(r.scrap_quantity),0) INTO returned_good,returned_scrap FROM public."ManufacturingFulfilment_returnreceipt" r JOIN public."ManufacturingFulfilment_deliveryline" d ON d.id=r.delivery_line_id WHERE d.pack_line_id=line_id AND r.manufacturer_id=NEW.manufacturer_id;
 IF line_qty IS NULL OR handled+lost>line_qty THEN RAISE EXCEPTION 'Delivered and lost quantities exceed dispatched goods'; END IF;
 IF reopened<>returned_good+returned_scrap+lost OR reusable<>returned_good THEN RAISE EXCEPTION 'Replacement demand and reusable output must reconcile'; END IF;
 RETURN NEW;
END $$
"""


def enable(apps,schema_editor):
 if schema_editor.connection.vendor!='postgresql':return
 sql=schema_editor.execute
 for name in KEYS:sql(f'ALTER TABLE "ManufacturingFulfilment_{name}" ADD CONSTRAINT shipping_{name}_key UNIQUE(id,manufacturer_id)')
 sql('ALTER TABLE "ManufacturingFulfilment_pack" ADD CONSTRAINT shipping_pack_shipment_tenant FOREIGN KEY(shipment_id,manufacturer_id) REFERENCES "ManufacturingFulfilment_shipment"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
 for name in NAMES:
  table=f'"ManufacturingFulfilment_{name}"'
  for column,parent in PARENTS.get(name,[]):sql(f'ALTER TABLE {table} ADD CONSTRAINT shipping_{name}_{column}_tenant FOREIGN KEY({column},manufacturer_id) REFERENCES "{parent}"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
  sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
  read='public.zentro_can_access(manufacturer_id)';write='public.zentro_can_access(manufacturer_id,true)'
  sql(f'CREATE POLICY tenant_read ON {table} FOR SELECT USING ({read})')
  actor='created_by_id' if name=='shipment' else 'uploaded_by_id' if name=='shipmentattachment' else 'actor_id' if name!='deliveryline' else None
  insert=write+(f" AND {actor}::text=current_setting('zentro.user_id',true)" if actor else '')
  if name=='shipment':insert+=" AND status='draft' AND dispatched_at IS NULL AND delivered_at IS NULL"
  if name=='deliveryline':insert+=" AND EXISTS (SELECT 1 FROM \"ManufacturingFulfilment_deliveryreceipt\" r WHERE r.id=receipt_id AND r.actor_id::text=current_setting('zentro.user_id',true))"
  sql(f'CREATE POLICY tenant_insert ON {table} FOR INSERT WITH CHECK ({insert})')
  if name=='shipment':sql(f'CREATE POLICY tenant_update ON {table} FOR UPDATE USING ({write}) WITH CHECK ({write})')
 for function in [PACK_FREEZE,LINE_GUARD,SHIP_FREEZE,FACT_GUARD,RECONCILE]:sql(function)
 sql('REVOKE ALL ON FUNCTION public.zentro_shipping_reconcile() FROM PUBLIC')
 for name in ['deliveryreceipt','deliveryline','returnreceipt','transitloss']:sql(f'CREATE CONSTRAINT TRIGGER shipping_reconcile AFTER INSERT ON "ManufacturingFulfilment_{name}" DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_shipping_reconcile()')
 sql('CREATE TRIGGER shipping_freeze BEFORE UPDATE ON "ManufacturingFulfilment_shipment" FOR EACH ROW EXECUTE FUNCTION public.zentro_shipment_freeze()')
 for name in ['transitevent','deliveryreceipt','deliveryline','returnreceipt','transitloss']:sql(f'CREATE TRIGGER shipping_fact_guard BEFORE INSERT ON "ManufacturingFulfilment_{name}" FOR EACH ROW EXECUTE FUNCTION public.zentro_shipment_fact_guard()')


def disable(apps,schema_editor):
 if schema_editor.connection.vendor!='postgresql':return
 sql=schema_editor.execute
 for name in ['transitevent','deliveryreceipt','deliveryline','returnreceipt','transitloss']:sql(f'DROP TRIGGER shipping_fact_guard ON "ManufacturingFulfilment_{name}"')
 for name in ['deliveryreceipt','deliveryline','returnreceipt','transitloss']:sql(f'DROP TRIGGER shipping_reconcile ON "ManufacturingFulfilment_{name}"')
 sql('DROP FUNCTION public.zentro_shipping_reconcile()')
 sql('DROP FUNCTION public.zentro_shipment_fact_guard()')
 sql('DROP TRIGGER shipping_freeze ON "ManufacturingFulfilment_shipment"');sql('DROP FUNCTION public.zentro_shipment_freeze()')
 from importlib import import_module
 class RestoreFunctions:
  connection=schema_editor.connection
  def execute(self,statement):
   if statement.startswith('CREATE FUNCTION public.zentro_packing_'):sql(statement.replace('CREATE FUNCTION','CREATE OR REPLACE FUNCTION',1))
 import_module('ManufacturingFulfilment.migrations.0002_tenant_packing_security').enable(apps,RestoreFunctions())
 for name in NAMES:
  table=f'"ManufacturingFulfilment_{name}"'
  for policy in ['tenant_read','tenant_insert','tenant_update']:sql(f'DROP POLICY IF EXISTS {policy} ON {table}')
  sql(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')
  for column,parent in PARENTS.get(name,[]):sql(f'ALTER TABLE {table} DROP CONSTRAINT shipping_{name}_{column}_tenant')
 sql('ALTER TABLE "ManufacturingFulfilment_pack" DROP CONSTRAINT shipping_pack_shipment_tenant')
 for name in reversed(KEYS):sql(f'ALTER TABLE "ManufacturingFulfilment_{name}" DROP CONSTRAINT shipping_{name}_key')


class Migration(migrations.Migration):
 dependencies=[('ManufacturingFulfilment','0003_deliveryline_deliveryreceipt_returnreceipt_shipment_and_more')]
 operations=[migrations.RunPython(enable,disable)]
