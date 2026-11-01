from django.db import migrations

def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    schema_editor.execute('''ALTER POLICY notifications_insert ON "Notifications_preferenceevent" WITH CHECK (
      public.zentro_can_access(manufacturer_id) AND actor_id::text=current_setting('zentro.user_id',true)
      AND EXISTS(SELECT 1 FROM core_membership m WHERE m.id=recipient_id AND m.user_id::text=current_setting('zentro.user_id',true)))''')
    schema_editor.execute('''CREATE FUNCTION public.zentro_notification_recipient_guard() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM "Notifications_notice" n JOIN "EmployeeRequests_event" e ON e.id=n.request_event_id
        JOIN core_membership m ON m.id=n.recipient_id JOIN auth_user u ON u.id=m.user_id
        JOIN "Notifications_preference" p ON p.recipient_id=m.id
        WHERE n.id=NEW.notice_id AND n.manufacturer_id=NEW.manufacturer_id AND e.actor_id::text=current_setting('zentro.user_id',true)
          AND p.email_enabled AND m.active AND u.is_active AND length(btrim(u.email))>0 AND lower(btrim(u.email))=lower(btrim(NEW.address)))
        THEN RAISE EXCEPTION 'Delivery must use the opted-in source recipient and their current assigned email'; END IF;
      RETURN NEW; END $$''')
    schema_editor.execute('CREATE TRIGGER notifications_recipient_guard BEFORE INSERT ON "Notifications_delivery" FOR EACH ROW EXECUTE FUNCTION public.zentro_notification_recipient_guard()')

class Migration(migrations.Migration):
    dependencies=[('Notifications','0002_notification_security')]
    operations=[migrations.RunPython(enable)]
