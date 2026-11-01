from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    schema_editor.execute('''CREATE FUNCTION public.zentro_credentials_revoke() RETURNS trigger
      LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$ BEGIN
      IF (NEW.password,NEW.email,NEW.is_active) IS DISTINCT FROM (OLD.password,OLD.email,OLD.is_active) THEN
        UPDATE public.core_accountsession SET revoked=true,updated_at=clock_timestamp() WHERE user_id=NEW.id;
        UPDATE public."Identity_challenge" SET consumed_at=clock_timestamp() WHERE user_id=NEW.id AND consumed_at IS NULL;
        INSERT INTO public."Identity_event"(user_id,manufacturer_id,challenge_id,action,purpose,identifier_hash,source_hash,created_at)
          VALUES(NEW.id,NULL,NULL,'credentials_changed','password','','',clock_timestamp());
      END IF;
      RETURN NEW; END $$''')
    schema_editor.execute('REVOKE ALL ON FUNCTION public.zentro_credentials_revoke() FROM PUBLIC')
    schema_editor.execute('CREATE TRIGGER identity_credentials_revoke AFTER UPDATE ON auth_user FOR EACH ROW EXECUTE FUNCTION public.zentro_credentials_revoke()')


def disable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    schema_editor.execute('DROP TRIGGER identity_credentials_revoke ON auth_user')
    schema_editor.execute('DROP FUNCTION public.zentro_credentials_revoke()')


class Migration(migrations.Migration):
    dependencies=[('Identity','0002_security'),('auth','0012_alter_user_first_name_max_length')]
    operations=[migrations.RunPython(enable,disable)]
