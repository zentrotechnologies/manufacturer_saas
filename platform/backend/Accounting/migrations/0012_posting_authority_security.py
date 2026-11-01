from django.db import migrations


def secure(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table in ['postingpolicy','postingpolicyevent']:
        target=f'"Accounting_{table}"';access='public.zentro_can_access(manufacturer_id,true)'
        sql(f'ALTER TABLE {target} ENABLE ROW LEVEL SECURITY');sql(f'ALTER TABLE {target} FORCE ROW LEVEL SECURITY')
        sql(f'CREATE POLICY accounting_posting_read ON {target} FOR SELECT USING({access})')
        sql(f'CREATE POLICY accounting_posting_insert ON {target} FOR INSERT WITH CHECK({access})')
        if table=='postingpolicy':sql(f'CREATE POLICY accounting_posting_update ON {target} FOR UPDATE USING({access}) WITH CHECK({access})')
    sql('ALTER TABLE "Accounting_postingpolicy" ADD CONSTRAINT accounting_posting_book_fk FOREIGN KEY(book_id,manufacturer_id) REFERENCES "Accounting_book"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    sql('ALTER TABLE "Accounting_postingpolicyevent" ADD CONSTRAINT accounting_posting_policy_fk FOREIGN KEY(policy_id,manufacturer_id,book_id) REFERENCES "Accounting_postingpolicy"(id,manufacturer_id,book_id) DEFERRABLE INITIALLY DEFERRED')
    sql('ALTER TABLE "Accounting_ledgerentry" ADD CONSTRAINT accounting_ledger_authority_fk FOREIGN KEY(posting_policy_event_id,manufacturer_id,book_id) REFERENCES "Accounting_postingpolicyevent"(id,manufacturer_id,book_id) DEFERRABLE INITIALLY DEFERRED')
    sql('''CREATE FUNCTION public.zentro_posting_policy_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE field text; selected jsonb; canonical jsonb; valid integer; BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Retain posting authority and history'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) THEN RAISE EXCEPTION 'Manufacturer-admin context required'; END IF;
      IF TG_OP='INSERT' THEN
        IF NEW.version<>0 THEN RAISE EXCEPTION 'A posting policy starts at revision zero'; END IF;
      ELSIF NEW.id<>OLD.id OR NEW.book_id<>OLD.book_id OR NEW.manufacturer_id<>OLD.manufacturer_id OR NEW.version<>OLD.version+1
        THEN RAISE EXCEPTION 'Posting authority identity is permanent and revisions advance once'; END IF;
      PERFORM 1 FROM public."Accounting_book" WHERE id=NEW.book_id AND manufacturer_id=NEW.manufacturer_id AND (NOT NEW.active OR active) FOR UPDATE;
      IF NOT FOUND THEN RAISE EXCEPTION 'Same-tenant book and active book when enabling required'; END IF;
      FOREACH field IN ARRAY ARRAY['posting_memberships','reversal_memberships'] LOOP
        selected=to_jsonb(NEW)->field;
        IF jsonb_typeof(selected)<>'array' OR jsonb_array_length(selected)>20 THEN RAISE EXCEPTION 'Provide at most20 different administrator memberships'; END IF;
        IF EXISTS(SELECT 1 FROM jsonb_array_elements(selected) v WHERE jsonb_typeof(v)<>'number' OR v::text !~ '^[1-9][0-9]{0,18}$')
          THEN RAISE EXCEPTION 'Positive membership identifiers required'; END IF;
        IF EXISTS(SELECT 1 FROM jsonb_array_elements(selected) v WHERE v::text::numeric>9223372036854775807) THEN RAISE EXCEPTION 'Membership identifier out of range'; END IF;
        SELECT COALESCE(jsonb_agg(DISTINCT (v::text)::bigint ORDER BY (v::text)::bigint),'[]') INTO canonical FROM jsonb_array_elements(selected) v;
        IF selected IS DISTINCT FROM canonical OR (NEW.active AND selected='[]'::jsonb) THEN RAISE EXCEPTION 'Sorted distinct authority lists required; enabled lists cannot be empty'; END IF;
        SELECT count(*) INTO valid FROM public.core_membership m JOIN public.auth_user u ON u.id=m.user_id
          WHERE m.manufacturer_id=NEW.manufacturer_id AND selected @> to_jsonb(m.id)
          AND (NOT NEW.active OR (m.active AND u.is_active AND m.role='admin'));
        IF valid<>jsonb_array_length(selected) THEN RAISE EXCEPTION 'Authority must belong to this manufacturer and active administrators when enabled'; END IF;
      END LOOP;
      RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_posting_event_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE expected jsonb; posters jsonb; reversers jsonb; BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Posting authority history is immutable'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) OR NEW.actor_id::text IS DISTINCT FROM current_setting('zentro.user_id',true)
        OR length(btrim(NEW.reason))<10 OR length(NEW.reason)>2000 THEN RAISE EXCEPTION 'Current administrator and detailed authority reason required'; END IF;
      SELECT to_jsonb(p)-'manufacturer_id' INTO expected FROM public."Accounting_postingpolicy" p
        WHERE p.id=NEW.policy_id AND p.book_id=NEW.book_id AND p.manufacturer_id=NEW.manufacturer_id AND p.version=NEW.version;
      IF expected IS NULL THEN RAISE EXCEPTION 'Current exact policy revision required'; END IF;
      SELECT COALESCE(jsonb_agg(jsonb_build_object('membership_id',m.id,'user_id',u.id,'username',u.username) ORDER BY m.id),'[]') INTO posters
        FROM public.core_membership m JOIN public.auth_user u ON u.id=m.user_id
        WHERE m.manufacturer_id=NEW.manufacturer_id AND (expected->'posting_memberships') @> to_jsonb(m.id);
      SELECT COALESCE(jsonb_agg(jsonb_build_object('membership_id',m.id,'user_id',u.id,'username',u.username) ORDER BY m.id),'[]') INTO reversers
        FROM public.core_membership m JOIN public.auth_user u ON u.id=m.user_id
        WHERE m.manufacturer_id=NEW.manufacturer_id AND (expected->'reversal_memberships') @> to_jsonb(m.id);
      expected=expected || jsonb_build_object('posters',posters,'reversers',reversers);
      IF NEW.snapshot IS DISTINCT FROM expected
        THEN RAISE EXCEPTION 'Exact posting authority and actor-label snapshot required'; END IF;
      NEW.created_at=clock_timestamp();RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_posting_audit_required() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM public."Accounting_postingpolicyevent" WHERE policy_id=NEW.id AND version=NEW.version AND manufacturer_id=NEW.manufacturer_id)
        THEN RAISE EXCEPTION 'Every posting authority revision requires exact retained history'; END IF;
      RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_ledger_actor_allowed(book bigint,reversing boolean) RETURNS boolean LANGUAGE sql STABLE AS $$
      SELECT EXISTS(SELECT 1 FROM public."Accounting_postingpolicy" p
        JOIN public.core_membership m ON m.manufacturer_id=p.manufacturer_id JOIN public.auth_user u ON u.id=m.user_id
        WHERE p.book_id=$1 AND p.active AND public.zentro_can_access(p.manufacturer_id,true)
        AND m.active AND u.is_active AND m.role='admin' AND m.user_id::text=current_setting('zentro.user_id',true)
        AND (CASE WHEN $2 THEN p.reversal_memberships ELSE p.posting_memberships END) @> to_jsonb(m.id))
    $$''')
    sql('''CREATE FUNCTION public.zentro_ledger_authority_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE p public."Accounting_postingpolicy"; original public."Accounting_ledgerentry"; frozen jsonb; actor bigint; BEGIN
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) THEN RAISE EXCEPTION 'Manufacturer-admin context required'; END IF;
      actor=NULLIF(current_setting('zentro.user_id',true),'')::bigint;
      IF actor IS DISTINCT FROM NEW.actor_id THEN RAISE EXCEPTION 'Ledger actor must be the current administrator'; END IF;
      PERFORM 1 FROM public."Accounting_book" WHERE id=NEW.book_id AND manufacturer_id=NEW.manufacturer_id AND active FOR UPDATE;
      IF NOT FOUND THEN RAISE EXCEPTION 'An active same-tenant book is required'; END IF;
      SELECT * INTO p FROM public."Accounting_postingpolicy" WHERE book_id=NEW.book_id AND manufacturer_id=NEW.manufacturer_id FOR UPDATE;
      IF NOT FOUND OR NOT p.active OR NOT public.zentro_ledger_actor_allowed(NEW.book_id,NEW.reverses_id IS NOT NULL)
        THEN RAISE EXCEPTION 'Explicit active assigned posting or reversal authority required'; END IF;
      PERFORM 1 FROM public."Accounting_postingpolicyevent" WHERE id=NEW.posting_policy_event_id AND policy_id=p.id
        AND book_id=NEW.book_id AND manufacturer_id=NEW.manufacturer_id AND version=p.version;
      IF NOT FOUND THEN RAISE EXCEPTION 'Ledger must retain current exact posting authority revision'; END IF;
      IF NEW.reverses_id IS NULL THEN
        SELECT to_jsonb(r)-ARRAY['manufacturer_id','created_at'] INTO frozen FROM public."Accounting_journalreview" r
          WHERE id=NEW.source_review_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id;
      ELSE
        SELECT * INTO original FROM public."Accounting_ledgerentry" WHERE id=NEW.reverses_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id;
        frozen=original.review_snapshot;
        IF original.actor_id=actor AND NOT p.allow_original_poster_reverse THEN RAISE EXCEPTION 'A different authorised administrator must reverse this original'; END IF;
      END IF;
      IF frozen IS NULL THEN RAISE EXCEPTION 'A retained same-book source is required'; END IF;
      IF NOT p.allow_contributors AND (frozen->'source_snapshot'->'contributors') @> to_jsonb(actor)
        THEN RAISE EXCEPTION 'Contributor separation is required for this posting authority'; END IF;
      IF NOT p.allow_reviewers AND EXISTS(SELECT 1 FROM jsonb_array_elements(frozen->'votes') v WHERE (v->>'actor')::bigint=actor)
        THEN RAISE EXCEPTION 'Approval-voter separation is required for this posting authority'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER accounting_posting_policy_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_postingpolicy" FOR EACH ROW EXECUTE FUNCTION public.zentro_posting_policy_guard()')
    sql('CREATE TRIGGER accounting_posting_event_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_postingpolicyevent" FOR EACH ROW EXECUTE FUNCTION public.zentro_posting_event_guard()')
    sql('CREATE CONSTRAINT TRIGGER accounting_posting_audit AFTER INSERT OR UPDATE ON "Accounting_postingpolicy" DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_posting_audit_required()')
    sql('CREATE TRIGGER accounting_ledger_authority_guard BEFORE INSERT ON "Accounting_ledgerentry" FOR EACH ROW EXECUTE FUNCTION public.zentro_ledger_authority_guard()')
    # The immutable ledger has no UPDATE grant. Its original/parent rows cannot
    # change, and the authority guard already holds the mutable book lock.
    # Remove only these historical storage-only locks, retaining all validators.
    for function,fragment in [
        ('zentro_ledger_entry_guard','WHERE id=NEW.reverses_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;'),
        ('zentro_ledger_line_guard','WHERE id=NEW.entry_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;')]:
        with schema_editor.connection.cursor() as cursor:
            cursor.execute('SELECT pg_get_functiondef(%s::regprocedure)',[f'public.{function}()'])
            definition=cursor.fetchone()[0]
        if definition.count(fragment)!=1:raise RuntimeError('Unexpected historical ledger guard definition; review before changing its immutable-row lock.')
        sql(definition.replace(fragment,fragment.replace(' FOR UPDATE','')))
    sql('CREATE POLICY accounting_ledger_insert ON "Accounting_ledgerentry" FOR INSERT WITH CHECK(public.zentro_can_access(manufacturer_id,true) AND public.zentro_ledger_actor_allowed(book_id,reverses_id IS NOT NULL))')
    sql('''CREATE POLICY accounting_ledger_line_insert ON "Accounting_ledgerline" FOR INSERT WITH CHECK(public.zentro_can_access(manufacturer_id,true)
      AND EXISTS(SELECT 1 FROM public."Accounting_ledgerentry" e WHERE e.id="Accounting_ledgerline".entry_id AND e.manufacturer_id="Accounting_ledgerline".manufacturer_id
      AND e.book_id="Accounting_ledgerline".book_id AND e.actor_id::text=current_setting('zentro.user_id',true)))''')
    sql('''DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN
      GRANT SELECT,INSERT,UPDATE ON "Accounting_postingpolicy" TO zentro_manufacturer_app;
      GRANT SELECT,INSERT ON "Accounting_postingpolicyevent","Accounting_ledgerentry","Accounting_ledgerline" TO zentro_manufacturer_app;
      REVOKE UPDATE,DELETE,TRUNCATE ON "Accounting_ledgerentry","Accounting_ledgerline" FROM zentro_manufacturer_app;
      GRANT USAGE ON SEQUENCE "Accounting_postingpolicy_id_seq","Accounting_postingpolicyevent_id_seq","Accounting_ledgerentry_id_seq","Accounting_ledgerline_id_seq" TO zentro_manufacturer_app;
    END IF; END $$''')


class Migration(migrations.Migration):
    dependencies=[('Accounting','0011_explicit_posting_authority')]
    operations=[migrations.RunPython(secure)]
