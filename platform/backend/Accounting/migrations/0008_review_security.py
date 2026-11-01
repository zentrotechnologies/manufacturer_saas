from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table in ['reviewpolicy','reviewpolicyevent','journalreview','journalreviewevent']:
        target=f'"Accounting_{table}"'
        sql(f'ALTER TABLE {target} ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE {target} FORCE ROW LEVEL SECURITY')
        sql(f'CREATE POLICY accounting_review_read ON {target} FOR SELECT USING(public.zentro_can_access(manufacturer_id,true))')
        sql(f'CREATE POLICY accounting_review_insert ON {target} FOR INSERT WITH CHECK(public.zentro_can_access(manufacturer_id,true))')
        if table in ['reviewpolicy','journalreview']:
            sql(f'CREATE POLICY accounting_review_update ON {target} FOR UPDATE USING(public.zentro_can_access(manufacturer_id,true)) WITH CHECK(public.zentro_can_access(manufacturer_id,true))')
    sql('ALTER TABLE "Accounting_reviewpolicy" ADD CONSTRAINT accounting_review_book_fk FOREIGN KEY(book_id,manufacturer_id) REFERENCES "Accounting_book"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    for table,field,target in [('reviewpolicyevent','policy','reviewpolicy'),('journalreview','policy_event','reviewpolicyevent'),('journalreview','journal','journal'),('journalreviewevent','review','journalreview')]:
        sql(f'ALTER TABLE "Accounting_{table}" ADD CONSTRAINT accounting_{table}_{field}_fk FOREIGN KEY({field}_id,manufacturer_id,book_id) REFERENCES "Accounting_{target}"(id,manufacturer_id,book_id) DEFERRABLE INITIALLY DEFERRED')
    sql('ALTER TABLE "Accounting_journalreview" ADD CONSTRAINT accounting_review_journal_revision FOREIGN KEY(journal_id,journal_version) REFERENCES "Accounting_journalevent"(journal_id,version) DEFERRABLE INITIALLY DEFERRED')
    sql('''CREATE FUNCTION public.zentro_review_policy_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE canonical jsonb; valid integer; parent_active boolean; BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Retain review policy history'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) THEN RAISE EXCEPTION 'Manufacturer Admin context required'; END IF;
      IF TG_OP='INSERT' THEN
        IF NEW.version<>0 THEN RAISE EXCEPTION 'A policy starts at revision zero'; END IF;
      ELSIF NEW.id<>OLD.id OR NEW.manufacturer_id<>OLD.manufacturer_id OR NEW.book_id<>OLD.book_id OR NEW.version<>OLD.version+1 THEN
        RAISE EXCEPTION 'Policy identity is permanent and versions advance once';
      END IF;
      SELECT active INTO parent_active FROM public."Accounting_book" WHERE id=NEW.book_id AND manufacturer_id=NEW.manufacturer_id FOR UPDATE;
      IF parent_active IS NULL OR (NEW.active AND NOT parent_active) THEN RAISE EXCEPTION 'Active same-tenant book required'; END IF;
      IF jsonb_typeof(NEW.reviewer_memberships)<>'array' THEN RAISE EXCEPTION 'Reviewer list required'; END IF;
      IF jsonb_array_length(NEW.reviewer_memberships)>20 OR (NEW.active AND jsonb_array_length(NEW.reviewer_memberships)=0)
        OR EXISTS(SELECT 1 FROM jsonb_array_elements(NEW.reviewer_memberships) x WHERE jsonb_typeof(x)<>'number' OR x::text !~ '^[1-9][0-9]{0,18}$')
        THEN RAISE EXCEPTION 'Choose up to twenty distinct reviewers'; END IF;
      SELECT COALESCE(jsonb_agg(id ORDER BY id),'[]') INTO canonical FROM (SELECT DISTINCT value::text::bigint id FROM jsonb_array_elements(NEW.reviewer_memberships)) q;
      IF canonical IS DISTINCT FROM NEW.reviewer_memberships THEN RAISE EXCEPTION 'Reviewer IDs must be unique and sorted'; END IF;
      SELECT count(*) INTO valid FROM public.core_membership m JOIN public.auth_user u ON u.id=m.user_id
        WHERE m.manufacturer_id=NEW.manufacturer_id AND NEW.reviewer_memberships @> to_jsonb(m.id)
          AND (NOT NEW.active OR (m.active AND u.is_active AND m.role='admin'));
      IF valid<>jsonb_array_length(NEW.reviewer_memberships) THEN RAISE EXCEPTION 'Same-tenant eligible administrator reviewers required'; END IF;
      RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_review_source_evidence(journal bigint,revision integer) RETURNS jsonb LANGUAGE sql STABLE AS $$
      SELECT COALESCE(jsonb_agg(jsonb_build_object('id',e.id,'reference',e.reference,'revision',e.revision,'title',e.title,
        'sha256',e.sha256,'size',e.size,'uploaded_by_id',e.uploaded_by_id) ORDER BY e.id),'[]')
      FROM public."Accounting_evidence" e WHERE e.journal_id=$1 AND e.journal_version=$2
        AND NOT EXISTS(SELECT 1 FROM public."Accounting_evidencewithdrawal" w WHERE w.evidence_id=e.id)
    $$''')
    sql('''CREATE FUNCTION public.zentro_journal_review_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE j public."Accounting_journal"; p public."Accounting_reviewpolicy"; pe public."Accounting_reviewpolicyevent";
        evidence jsonb; contributors jsonb; reviewers jsonb; original jsonb; expected jsonb; vote jsonb; decision text;
        actor bigint; target_status text; BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Retain journal reviews'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) THEN RAISE EXCEPTION 'Manufacturer Admin context required'; END IF;
      actor=NULLIF(current_setting('zentro.user_id',true),'')::bigint;
      SELECT * INTO j FROM public."Accounting_journal" WHERE id=NEW.journal_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
      IF NOT FOUND THEN RAISE EXCEPTION 'Same-tenant saved journal required'; END IF;
      SELECT * INTO pe FROM public."Accounting_reviewpolicyevent" WHERE id=NEW.policy_event_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id;
      IF NOT FOUND THEN RAISE EXCEPTION 'Same-book immutable policy revision required'; END IF;
      SELECT * INTO p FROM public."Accounting_reviewpolicy" WHERE id=pe.policy_id AND manufacturer_id=NEW.manufacturer_id;
      IF TG_OP='INSERT' THEN
        IF NEW.version<>0 OR NEW.status<>'pending' OR NEW.votes<>'[]'::jsonb OR NEW.created_by_id<>actor
          OR j.version<>NEW.journal_version OR NOT p.active OR p.version<>pe.version THEN RAISE EXCEPTION 'A new review uses the current saved journal and active policy'; END IF;
        IF NOT EXISTS(SELECT 1 FROM public."Accounting_book" b JOIN public."Accounting_financialyear" y ON y.book_id=b.id
          WHERE b.id=j.book_id AND b.active AND y.id=j.financial_year_id AND y.active AND NOT y.closed) THEN RAISE EXCEPTION 'Open active accounting book and year required'; END IF;
        SELECT snapshot INTO original FROM public."Accounting_journalevent" WHERE journal_id=j.id AND version=j.version AND manufacturer_id=NEW.manufacturer_id;
        evidence=public.zentro_review_source_evidence(j.id,j.version);
        SELECT jsonb_agg(uid ORDER BY uid) INTO contributors FROM (
          SELECT actor_id uid FROM public."Accounting_journalevent" WHERE journal_id=j.id
          UNION SELECT j.created_by_id UNION SELECT NEW.created_by_id
          UNION SELECT (value->>'uploaded_by_id')::bigint FROM jsonb_array_elements(evidence)) q;
        SELECT COALESCE(jsonb_agg(jsonb_build_object('membership_id',m.id,'user_id',u.id,'username',u.username) ORDER BY m.id),'[]') INTO reviewers
          FROM public.core_membership m JOIN public.auth_user u ON u.id=m.user_id
          WHERE m.manufacturer_id=NEW.manufacturer_id AND m.active AND u.is_active AND m.role='admin'
            AND p.reviewer_memberships @> to_jsonb(m.id) AND (p.allow_contributors OR NOT contributors @> to_jsonb(u.id));
        expected=jsonb_build_object('journal',original,'evidence',evidence,'contributors',contributors,'reviewers',reviewers);
        IF jsonb_array_length(reviewers)=0 OR NEW.source_snapshot IS DISTINCT FROM expected THEN RAISE EXCEPTION 'Review must freeze the exact eligible reviewer, journal and evidence bundle'; END IF;
      ELSE
        IF (to_jsonb(NEW)-ARRAY['status','version','votes']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['status','version','votes'])
          OR NEW.version<>OLD.version+1 THEN RAISE EXCEPTION 'Review source is immutable and decision versions advance once'; END IF;
        IF NEW.status='withdrawn' AND OLD.status IN ('pending','approved') AND NEW.votes=OLD.votes THEN RETURN NEW; END IF;
        IF OLD.status<>'pending' OR NOT p.active OR pe.version<>p.version THEN RAISE EXCEPTION 'Current pending review and policy required'; END IF;
        IF NOT EXISTS(SELECT 1 FROM public."Accounting_book" b JOIN public."Accounting_financialyear" y ON y.book_id=b.id
          WHERE b.id=j.book_id AND b.active AND y.id=j.financial_year_id AND y.active AND NOT y.closed) THEN RAISE EXCEPTION 'Open active accounting book and year required'; END IF;
        IF jsonb_typeof(NEW.votes)<>'array' OR jsonb_array_length(NEW.votes)<>jsonb_array_length(OLD.votes)+1
          OR (NEW.votes-(jsonb_array_length(NEW.votes)-1)) IS DISTINCT FROM OLD.votes THEN RAISE EXCEPTION 'Append exactly one decision'; END IF;
        vote=NEW.votes->(jsonb_array_length(NEW.votes)-1); decision=vote->>'decision';
        IF decision NOT IN ('approve','reject') OR vote IS DISTINCT FROM jsonb_build_object('actor',actor,'decision',decision)
          OR EXISTS(SELECT 1 FROM jsonb_array_elements(OLD.votes) v WHERE (v->>'actor')::bigint=actor)
          OR NOT EXISTS(SELECT 1 FROM jsonb_array_elements(OLD.source_snapshot->'reviewers') r JOIN public.core_membership m ON m.id=(r->>'membership_id')::bigint JOIN public.auth_user u ON u.id=m.user_id WHERE (r->>'user_id')::bigint=actor AND m.user_id=actor AND m.manufacturer_id=NEW.manufacturer_id AND m.active AND m.role='admin' AND u.is_active)
          THEN RAISE EXCEPTION 'One assigned eligible reviewer decision per actor required'; END IF;
        target_status=CASE WHEN decision='reject' THEN 'rejected' WHEN p.mode='any' OR jsonb_array_length(NEW.votes)=jsonb_array_length(OLD.source_snapshot->'reviewers') THEN 'approved' ELSE 'pending' END;
        IF NEW.status<>target_status THEN RAISE EXCEPTION 'Review state must follow its configured vote rule'; END IF;
      END IF;
      RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_review_event_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE expected jsonb; labels jsonb; r public."Accounting_journalreview"; BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Review history is append-only'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) OR NEW.actor_id::text IS DISTINCT FROM current_setting('zentro.user_id',true)
        OR length(btrim(NEW.reason))<10 OR length(NEW.reason)>2000 THEN RAISE EXCEPTION 'Review actor and reason required'; END IF;
      IF TG_TABLE_NAME='Accounting_reviewpolicyevent' THEN
        SELECT to_jsonb(p)-'manufacturer_id' INTO expected FROM public."Accounting_reviewpolicy" p
          WHERE p.id=NEW.policy_id AND p.manufacturer_id=NEW.manufacturer_id AND p.book_id=NEW.book_id AND p.version=NEW.version;
        SELECT COALESCE(jsonb_agg(jsonb_build_object('membership_id',m.id,'user_id',u.id,'username',u.username) ORDER BY m.id),'[]') INTO labels
          FROM public.core_membership m JOIN public.auth_user u ON u.id=m.user_id
          WHERE m.manufacturer_id=NEW.manufacturer_id AND (expected->'reviewer_memberships') @> to_jsonb(m.id);
        expected=expected || jsonb_build_object('reviewers',labels);
      ELSE
        IF NEW.request_hash !~ '^[0-9a-f]{64}$' THEN RAISE EXCEPTION 'Review request evidence required'; END IF;
        SELECT * INTO r FROM public."Accounting_journalreview" WHERE id=NEW.review_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id AND version=NEW.version;
        IF NOT FOUND THEN RAISE EXCEPTION 'Review event must match a current saved review revision'; END IF;
        expected=to_jsonb(r)-ARRAY['manufacturer_id','created_at'];
        IF (NEW.action='submit' AND (r.version<>0 OR r.created_by_id<>NEW.actor_id))
          OR (NEW.action='withdraw' AND (r.version=0 OR r.status<>'withdrawn'))
          OR (NEW.action IN ('approve','reject') AND (r.version=0 OR r.votes->(jsonb_array_length(r.votes)-1) IS DISTINCT FROM jsonb_build_object('actor',NEW.actor_id,'decision',NEW.action)))
          THEN RAISE EXCEPTION 'Review event must describe the exact current action'; END IF;
      END IF;
      IF expected IS NULL OR NEW.snapshot IS DISTINCT FROM expected THEN RAISE EXCEPTION 'Exact current review audit snapshot required'; END IF;
      NEW.created_at=clock_timestamp(); RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_review_audit_required() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF TG_TABLE_NAME='Accounting_reviewpolicy' THEN
        IF NOT EXISTS(SELECT 1 FROM public."Accounting_reviewpolicyevent" WHERE policy_id=NEW.id AND version=NEW.version AND manufacturer_id=NEW.manufacturer_id) THEN RAISE EXCEPTION 'Policy audit required'; END IF;
      ELSE
        IF NOT EXISTS(SELECT 1 FROM public."Accounting_journalreviewevent" WHERE review_id=NEW.id AND version=NEW.version AND manufacturer_id=NEW.manufacturer_id) THEN RAISE EXCEPTION 'Review audit required'; END IF;
      END IF; RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_review_freeze_journal() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE journal_key bigint; BEGIN
      journal_key=CASE WHEN TG_TABLE_NAME='Accounting_journal' THEN (to_jsonb(NEW)->>'id')::bigint ELSE (to_jsonb(NEW)->>'journal_id')::bigint END;
      IF EXISTS(SELECT 1 FROM public."Accounting_journalreview" WHERE journal_id=journal_key AND status IN ('pending','approved'))
        THEN RAISE EXCEPTION 'Withdraw the pending or approved review before changing journal contents or evidence'; END IF;
      RETURN NEW;
    END $$''')
    for table,function in [('reviewpolicy','zentro_review_policy_guard'),('journalreview','zentro_journal_review_guard')]:
        sql(f'CREATE TRIGGER accounting_review_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_{table}" FOR EACH ROW EXECUTE FUNCTION public.{function}()')
        sql(f'CREATE CONSTRAINT TRIGGER accounting_review_audit AFTER INSERT OR UPDATE ON "Accounting_{table}" DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_review_audit_required()')
    for table in ['reviewpolicyevent','journalreviewevent']:
        sql(f'CREATE TRIGGER accounting_review_event BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_{table}" FOR EACH ROW EXECUTE FUNCTION public.zentro_review_event_guard()')
    sql('CREATE TRIGGER accounting_review_freeze BEFORE UPDATE ON "Accounting_journal" FOR EACH ROW EXECUTE FUNCTION public.zentro_review_freeze_journal()')
    for table in ['evidence','evidencewithdrawal']:
        sql(f'CREATE TRIGGER accounting_review_freeze BEFORE INSERT ON "Accounting_{table}" FOR EACH ROW EXECUTE FUNCTION public.zentro_review_freeze_journal()')
    sql('''DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN
      GRANT SELECT,INSERT,UPDATE ON "Accounting_reviewpolicy","Accounting_journalreview" TO zentro_manufacturer_app;
      GRANT SELECT,INSERT ON "Accounting_reviewpolicyevent","Accounting_journalreviewevent" TO zentro_manufacturer_app;
      GRANT USAGE ON SEQUENCE "Accounting_reviewpolicy_id_seq","Accounting_reviewpolicyevent_id_seq","Accounting_journalreview_id_seq","Accounting_journalreviewevent_id_seq" TO zentro_manufacturer_app;
    END IF; END $$''')


class Migration(migrations.Migration):
    dependencies=[('Accounting','0007_journal_review_workflow')]
    operations=[migrations.RunPython(enable)]
