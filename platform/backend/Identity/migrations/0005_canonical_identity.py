from django.db import migrations


def seed(apps,schema_editor):
    User=apps.get_model('auth','User');Identifier=apps.get_model('Identity','Identifier');Contact=apps.get_model('Identity','Contact')
    seen={}
    for user in User.objects.all():
        if not user.username.strip():raise RuntimeError('An existing account has an empty username; resolve before identity migration.')
        for key in set([user.username.strip().lower(),user.email.strip().lower()])-set(['']):
            if key in seen and seen[key]!=user.pk:raise RuntimeError('Existing identity collision: no accounts changed. Resolve duplicate usernames/emails before migration.')
            seen[key]=user.pk
    for key,pk in seen.items():Identifier.objects.get_or_create(key=key,defaults={'user_id':pk})
    for user in User.objects.all():Contact.objects.get_or_create(user_id=user.pk)


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    sql('''CREATE FUNCTION public.zentro_sync_identifiers(subject bigint) RETURNS void
      LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
      DECLARE username_value text; email_value text; mobile_value text;
      BEGIN
        SELECT lower(btrim(username)),lower(btrim(email)) INTO username_value,email_value FROM public.auth_user WHERE id=subject FOR UPDATE;
        IF username_value IS NULL OR username_value='' THEN RAISE EXCEPTION 'Username is required' USING ERRCODE='23514'; END IF;
        SELECT mobile INTO mobile_value FROM public."Identity_contact" WHERE user_id=subject;
        DELETE FROM public."Identity_identifier" WHERE user_id=subject;
        INSERT INTO public."Identity_identifier"(key,user_id)
          SELECT DISTINCT v,subject FROM unnest(ARRAY[username_value,email_value,mobile_value]) v WHERE v IS NOT NULL AND v<>'' ORDER BY v;
      END $$''')
    sql('REVOKE ALL ON FUNCTION public.zentro_sync_identifiers(bigint) FROM PUBLIC')
    sql('''CREATE FUNCTION public.zentro_identifier_user_trigger() RETURNS trigger
      LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$ BEGIN
      PERFORM public.zentro_sync_identifiers(NEW.id); RETURN NEW; END $$''')
    sql('REVOKE ALL ON FUNCTION public.zentro_identifier_user_trigger() FROM PUBLIC')
    sql('CREATE TRIGGER identity_namespace_user AFTER INSERT OR UPDATE ON auth_user FOR EACH ROW EXECUTE FUNCTION public.zentro_identifier_user_trigger()')
    sql('''CREATE FUNCTION public.zentro_identifier_contact_trigger() RETURNS trigger
      LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$ BEGIN
      IF TG_OP='UPDATE' AND NEW.user_id<>OLD.user_id THEN RAISE EXCEPTION 'Contact owner is immutable'; END IF;
      PERFORM public.zentro_sync_identifiers(NEW.user_id);
      IF (TG_OP='INSERT' AND NEW.mobile<>'') OR (TG_OP='UPDATE' AND NEW.mobile IS DISTINCT FROM OLD.mobile) THEN
        UPDATE public.core_accountsession SET revoked=true,updated_at=clock_timestamp() WHERE user_id=NEW.user_id;
        UPDATE public."Identity_challenge" SET consumed_at=clock_timestamp() WHERE user_id=NEW.user_id AND consumed_at IS NULL;
        INSERT INTO public."Identity_event"(user_id,manufacturer_id,challenge_id,action,purpose,identifier_hash,source_hash,created_at)
          VALUES(NEW.user_id,NULL,NULL,'credentials_changed','password','','',clock_timestamp());
      END IF;
      RETURN NEW; END $$''')
    sql('REVOKE ALL ON FUNCTION public.zentro_identifier_contact_trigger() FROM PUBLIC')
    sql('CREATE TRIGGER identity_namespace_contact AFTER INSERT OR UPDATE ON "Identity_contact" FOR EACH ROW EXECUTE FUNCTION public.zentro_identifier_contact_trigger()')
    for name in ['identifier','contact']:
        table=f'"Identity_{name}"'
        sql(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
    # Registry writes belong to trusted database triggers, never the runtime role.
    sql('''CREATE POLICY registry_read ON "Identity_identifier" FOR SELECT USING (current_setting('zentro.auth_operation',true)='on')''')
    read="public.zentro_access_admin() OR user_id::text=current_setting('zentro.user_id',true) OR EXISTS (SELECT 1 FROM core_membership m WHERE m.user_id=user_id AND public.zentro_can_access(m.manufacturer_id,true))"
    read=read.replace('m.user_id=user_id','m.user_id="Identity_contact".user_id')
    write="public.zentro_access_admin() OR (EXISTS (SELECT 1 FROM core_membership m JOIN auth_user u ON u.id=m.user_id WHERE m.user_id=\"Identity_contact\".user_id AND NOT u.is_superuser AND NOT u.is_staff AND (m.role='employee' OR m.user_id::text=current_setting('zentro.user_id',true)) AND public.zentro_can_access(m.manufacturer_id,true)) AND (SELECT count(*) FROM core_membership x WHERE x.user_id=\"Identity_contact\".user_id)=1)"
    sql(f'CREATE POLICY contact_read ON "Identity_contact" FOR SELECT USING ({read})')
    sql(f'CREATE POLICY contact_insert ON "Identity_contact" FOR INSERT WITH CHECK ({write})')
    sql(f'CREATE POLICY contact_update ON "Identity_contact" FOR UPDATE USING ({write}) WITH CHECK ({write})')


class Migration(migrations.Migration):
    dependencies=[('Identity','0004_identifier_contact_contact_identity_unique_mobile_and_more')]
    # Install DDL first to avoid pending deferred FK events during ALTER TABLE.
    # Blank contacts only synchronize keys; they do not revoke existing users.
    operations=[migrations.RunPython(enable),migrations.RunPython(seed)]
