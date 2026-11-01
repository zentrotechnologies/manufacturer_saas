from django.db import migrations


def secure(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table in ['ledgerentry','ledgerline']:
        target=f'"Accounting_{table}"'
        sql(f'ALTER TABLE {target} ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE {target} FORCE ROW LEVEL SECURITY')
        # There is deliberately no write policy or application write grant yet.
        sql(f'CREATE POLICY accounting_ledger_read ON {target} FOR SELECT USING(public.zentro_can_access(manufacturer_id,true))')
    sql('ALTER TABLE "Accounting_ledgerentry" ADD CONSTRAINT accounting_ledger_book_fk FOREIGN KEY(book_id,manufacturer_id) REFERENCES "Accounting_book"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    for table,field,target in [('ledgerentry','financial_year','financialyear'),('ledgerentry','source_review','journalreview'),
            ('ledgerentry','reverses','ledgerentry'),('ledgerline','entry','ledgerentry'),('ledgerline','account','account')]:
        sql(f'ALTER TABLE "Accounting_{table}" ADD CONSTRAINT accounting_{table}_{field}_fk FOREIGN KEY({field}_id,manufacturer_id,book_id) REFERENCES "Accounting_{target}"(id,manufacturer_id,book_id) DEFERRABLE INITIALLY DEFERRED')
    sql('''CREATE FUNCTION public.zentro_ledger_entry_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE r public."Accounting_journalreview"; j public."Accounting_journal";
        original public."Accounting_ledgerentry"; expected jsonb; BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Ledger entries are immutable; retain originals and use a linked reversal'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true)
        OR NEW.actor_id::text IS DISTINCT FROM current_setting('zentro.user_id',true)
        OR NEW.request_hash !~ '^[0-9a-f]{64}$' OR length(btrim(NEW.reason))<10 OR length(NEW.reason)>2000
        OR length(btrim(NEW.reference))<3 OR length(NEW.reference)>80
        OR length(btrim(NEW.narration))<10 OR length(NEW.narration)>4000 OR NEW.currency<>'INR'
        THEN RAISE EXCEPTION 'Ledger requires manufacturer-admin actor, detailed reason, reference and request evidence'; END IF;
      PERFORM 1 FROM public."Accounting_book" WHERE id=NEW.book_id AND manufacturer_id=NEW.manufacturer_id AND active AND currency=NEW.currency FOR UPDATE;
      IF NOT FOUND THEN RAISE EXCEPTION 'Active same-tenant INR book required'; END IF;
      PERFORM 1 FROM public."Accounting_financialyear" WHERE id=NEW.financial_year_id AND manufacturer_id=NEW.manufacturer_id
        AND book_id=NEW.book_id AND active AND NOT closed AND NEW.entry_date BETWEEN starts_on AND ends_on FOR UPDATE;
      IF NOT FOUND THEN RAISE EXCEPTION 'Entry date requires an active open financial year in the same book'; END IF;
      IF NEW.reverses_id IS NULL THEN
        SELECT * INTO r FROM public."Accounting_journalreview" WHERE id=NEW.source_review_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
        IF NOT FOUND OR r.status<>'approved' OR r.version<>NEW.source_review_version THEN RAISE EXCEPTION 'Current approved review revision required'; END IF;
        PERFORM 1 FROM public."Accounting_reviewpolicyevent" e JOIN public."Accounting_reviewpolicy" p ON p.id=e.policy_id
          WHERE e.id=r.policy_event_id AND e.manufacturer_id=NEW.manufacturer_id AND p.active AND p.version=e.version;
        IF NOT FOUND THEN RAISE EXCEPTION 'The approved review policy changed; resolve the review before posting'; END IF;
        SELECT * INTO j FROM public."Accounting_journal" WHERE id=r.journal_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
        expected=to_jsonb(r)-ARRAY['manufacturer_id','created_at'];
        IF j.version<>r.journal_version OR NEW.review_snapshot IS DISTINCT FROM expected
          OR NEW.financial_year_id<>j.financial_year_id OR NEW.entry_date<>j.entry_date
          OR NEW.reference<>j.reference OR NEW.narration<>j.narration
          OR NEW.debit_total<>(r.source_snapshot->'journal'->>'debit_total')::numeric
          OR NEW.credit_total<>(r.source_snapshot->'journal'->>'credit_total')::numeric
          THEN RAISE EXCEPTION 'Ledger must capture exact current approved source, date, reference and totals'; END IF;
      ELSE
        SELECT * INTO original FROM public."Accounting_ledgerentry" WHERE id=NEW.reverses_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
        IF NOT FOUND OR original.reverses_id IS NOT NULL THEN RAISE EXCEPTION 'Reverse one original entry, never a reversal'; END IF;
        IF NEW.source_review_id<>original.source_review_id OR NEW.source_review_version<>original.source_review_version
          OR NEW.review_snapshot IS DISTINCT FROM original.review_snapshot OR NEW.entry_date<original.entry_date
          OR NEW.debit_total<>original.credit_total OR NEW.credit_total<>original.debit_total
          THEN RAISE EXCEPTION 'Reversal must retain source, swap exact totals and use an appropriate date'; END IF;
      END IF;
      NEW.created_at=clock_timestamp();RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_ledger_line_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE root public."Accounting_ledgerentry"; account public."Accounting_account"; expected jsonb; original public."Accounting_ledgerline"; actual jsonb; BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Ledger lines are immutable'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) THEN RAISE EXCEPTION 'Manufacturer-admin context required'; END IF;
      SELECT * INTO root FROM public."Accounting_ledgerentry" WHERE id=NEW.entry_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
      IF NOT FOUND THEN RAISE EXCEPTION 'Same-tenant ledger entry required'; END IF;
      SELECT * INTO account FROM public."Accounting_account" WHERE id=NEW.account_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
      IF NOT FOUND OR NOT account.active OR NOT account.posting_allowed OR NEW.account_type<>account.account_type THEN RAISE EXCEPTION 'Active posting account of the same book required'; END IF;
      IF root.reverses_id IS NULL THEN
        expected=root.review_snapshot->'source_snapshot'->'journal'->'lines'->(NEW.position-1);
      ELSE
        SELECT * INTO original FROM public."Accounting_ledgerline" WHERE entry_id=root.reverses_id AND position=NEW.position AND manufacturer_id=NEW.manufacturer_id;
        IF NOT FOUND OR NEW.account_type<>original.account_type THEN RAISE EXCEPTION 'Retain original reversal account position and type'; END IF;
        expected=jsonb_build_object('position',original.position,'account_id',original.account_id,'account_code',original.account_code,
          'account_name',original.account_name,'description',original.description,'debit',original.credit::text,'credit',original.debit::text);
      END IF;
      actual=jsonb_build_object('position',NEW.position,'account_id',NEW.account_id,'account_code',NEW.account_code,
        'account_name',NEW.account_name,'description',NEW.description,'debit',NEW.debit::text,'credit',NEW.credit::text);
      IF expected IS NULL OR expected IS DISTINCT FROM actual THEN RAISE EXCEPTION 'Exact source lines or exact debit/credit reversal required'; END IF;
      RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_ledger_complete() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE positions integer; n integer; first_position integer; last_position integer; debits numeric; credits numeric; BEGIN
      positions=jsonb_array_length(NEW.review_snapshot->'source_snapshot'->'journal'->'lines');
      SELECT count(*),min(position),max(position),sum(debit),sum(credit) INTO n,first_position,last_position,debits,credits
        FROM public."Accounting_ledgerline" WHERE entry_id=NEW.id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id;
      IF n<2 OR n>500 OR n<>positions OR first_position<>1 OR last_position<>n
        OR debits IS DISTINCT FROM NEW.debit_total OR credits IS DISTINCT FROM NEW.credit_total OR debits<>credits
        THEN RAISE EXCEPTION 'Every ledger entry requires its full contiguous balanced immutable source lines'; END IF;
      RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_ledger_review_frozen() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF EXISTS(SELECT 1 FROM public."Accounting_ledgerentry" WHERE source_review_id=OLD.id AND manufacturer_id=OLD.manufacturer_id)
        THEN RAISE EXCEPTION 'An accounting source used by the ledger is permanently retained; reverse its entry instead'; END IF;
      RETURN CASE WHEN TG_OP='DELETE' THEN OLD ELSE NEW END;
    END $$''')
    sql('CREATE TRIGGER accounting_ledger_entry_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_ledgerentry" FOR EACH ROW EXECUTE FUNCTION public.zentro_ledger_entry_guard()')
    sql('CREATE TRIGGER accounting_ledger_line_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_ledgerline" FOR EACH ROW EXECUTE FUNCTION public.zentro_ledger_line_guard()')
    sql('CREATE CONSTRAINT TRIGGER accounting_ledger_complete AFTER INSERT ON "Accounting_ledgerentry" DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_ledger_complete()')
    sql('CREATE TRIGGER accounting_ledger_review_frozen BEFORE UPDATE OR DELETE ON "Accounting_journalreview" FOR EACH ROW EXECUTE FUNCTION public.zentro_ledger_review_frozen()')
    sql('''DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN
      REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON "Accounting_ledgerentry","Accounting_ledgerline" FROM zentro_manufacturer_app;
      REVOKE ALL ON SEQUENCE "Accounting_ledgerentry_id_seq","Accounting_ledgerline_id_seq" FROM zentro_manufacturer_app;
      GRANT SELECT ON "Accounting_ledgerentry","Accounting_ledgerline" TO zentro_manufacturer_app;
    END IF; END $$''')


class Migration(migrations.Migration):
    dependencies=[('Accounting','0009_immutable_ledger_facts')]
    operations=[migrations.RunPython(secure)]
