from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    for table in ['evidence','evidencewithdrawal']:
        sql(f'ALTER TABLE "Accounting_{table}" ADD CONSTRAINT accounting_{table}_journal_fk FOREIGN KEY (journal_id,manufacturer_id,book_id) REFERENCES "Accounting_journal"(id,manufacturer_id,book_id) DEFERRABLE INITIALLY DEFERRED')
        sql(f'ALTER TABLE "Accounting_{table}" ADD CONSTRAINT accounting_{table}_revision_fk FOREIGN KEY (journal_id,journal_version) REFERENCES "Accounting_journalevent"(journal_id,version) DEFERRABLE INITIALLY DEFERRED')
        sql(f'ALTER TABLE "Accounting_{table}" ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE "Accounting_{table}" FORCE ROW LEVEL SECURITY')
        sql(f'CREATE POLICY accounting_evidence_read ON "Accounting_{table}" FOR SELECT USING (public.zentro_can_access(manufacturer_id,true))')
        sql(f'CREATE POLICY accounting_evidence_insert ON "Accounting_{table}" FOR INSERT WITH CHECK (public.zentro_can_access(manufacturer_id,true))')
    sql('ALTER TABLE "Accounting_evidencewithdrawal" ADD CONSTRAINT accounting_withdraw_evidence_fk FOREIGN KEY (evidence_id,manufacturer_id,book_id,journal_id) REFERENCES "Accounting_evidence"(id,manufacturer_id,book_id,journal_id) DEFERRABLE INITIALLY DEFERRED')
    sql('''CREATE FUNCTION public.zentro_accounting_evidence_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE j public."Accounting_journal"; actor_id bigint; BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Journal evidence and withdrawals are immutable retained facts'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) THEN RAISE EXCEPTION 'Manufacturer Admin context required'; END IF;
      IF TG_TABLE_NAME='Accounting_evidence' THEN actor_id=NEW.uploaded_by_id; ELSE actor_id=NEW.actor_id; END IF;
      IF actor_id::text IS DISTINCT FROM current_setting('zentro.user_id',true) OR length(btrim(NEW.reason))<10 OR length(NEW.reason)>2000
        OR NEW.request_hash !~ '^[0-9a-f]{64}$' THEN RAISE EXCEPTION 'Evidence actor, detailed reason and request hash required'; END IF;
      SELECT * INTO j FROM public."Accounting_journal" WHERE id=NEW.journal_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
      IF NOT FOUND OR j.version<>NEW.journal_version OR j.status<>'draft' THEN RAISE EXCEPTION 'Evidence must identify the current draft revision'; END IF;
      IF TG_TABLE_NAME='Accounting_evidence' THEN
        IF (SELECT count(*) FROM public."Accounting_evidence" e WHERE e.journal_id=j.id)>=40 THEN RAISE EXCEPTION 'Journal retained-file limit reached'; END IF;
        IF length(btrim(NEW.reference))<3 OR length(btrim(NEW.title))<3 OR NEW.revision !~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,29}$'
          OR NEW.sha256 !~ '^[0-9a-f]{64}$' OR length(btrim(NEW.original_name))<1 OR NEW.original_name ~ '[[:cntrl:]]'
          OR NEW.file !~ ('^accounting_evidence/'||NEW.manufacturer_id||'/'||NEW.journal_id||'/[0-9a-f]{32}(_[A-Za-z0-9]{7})?\\.'||CASE WHEN NEW.content_type='application/pdf' THEN 'pdf' ELSE 'png' END||'$')
          THEN RAISE EXCEPTION 'Evidence identity, normalized file metadata and private path required'; END IF;
      ELSE
        IF NOT EXISTS(SELECT 1 FROM public."Accounting_evidence" e WHERE e.id=NEW.evidence_id AND e.journal_id=NEW.journal_id AND e.manufacturer_id=NEW.manufacturer_id AND e.book_id=NEW.book_id)
          THEN RAISE EXCEPTION 'Withdrawal evidence must belong to this journal and tenant'; END IF;
      END IF;
      NEW.created_at=clock_timestamp();RETURN NEW;
    END $$''')
    for table in ['evidence','evidencewithdrawal']:
        sql(f'CREATE TRIGGER accounting_evidence_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_{table}" FOR EACH ROW EXECUTE FUNCTION public.zentro_accounting_evidence_guard()')
    sql('''DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN
      GRANT SELECT,INSERT ON "Accounting_evidence","Accounting_evidencewithdrawal" TO zentro_manufacturer_app;
      GRANT USAGE ON SEQUENCE "Accounting_evidence_id_seq","Accounting_evidencewithdrawal_id_seq" TO zentro_manufacturer_app;
    END IF; END $$''')


class Migration(migrations.Migration):
    dependencies=[('Accounting','0005_evidence_evidencewithdrawal_and_more')]
    operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
