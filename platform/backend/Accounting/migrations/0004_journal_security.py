from django.db import migrations


def enable(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':return
    sql=schema_editor.execute
    sql('ALTER TABLE "Accounting_journal" ADD CONSTRAINT accounting_journal_year_tenant FOREIGN KEY (financial_year_id,manufacturer_id,book_id) REFERENCES "Accounting_financialyear"(id,manufacturer_id,book_id) DEFERRABLE INITIALLY DEFERRED')
    sql('ALTER TABLE "Accounting_journal" ADD CONSTRAINT accounting_journal_book_fk FOREIGN KEY (book_id,manufacturer_id) REFERENCES "Accounting_book"(id,manufacturer_id) DEFERRABLE INITIALLY DEFERRED')
    for table in ['journalline','journalevent']:
        sql(f'ALTER TABLE "Accounting_{table}" ADD CONSTRAINT accounting_{table}_journal_tenant FOREIGN KEY (journal_id,manufacturer_id,book_id) REFERENCES "Accounting_journal"(id,manufacturer_id,book_id) DEFERRABLE INITIALLY DEFERRED')
    sql('ALTER TABLE "Accounting_journalline" ADD CONSTRAINT accounting_line_account_tenant FOREIGN KEY (account_id,manufacturer_id,book_id) REFERENCES "Accounting_account"(id,manufacturer_id,book_id) DEFERRABLE INITIALLY DEFERRED')
    sql('ALTER TABLE "Accounting_journalline" ADD CONSTRAINT accounting_line_revision_fk FOREIGN KEY (journal_id,version) REFERENCES "Accounting_journalevent"(journal_id,version) DEFERRABLE INITIALLY DEFERRED')
    for table in ['journal','journalline','journalevent']:
        name=f'"Accounting_{table}"';access='public.zentro_can_access(manufacturer_id,true)'
        sql(f'ALTER TABLE {name} ENABLE ROW LEVEL SECURITY')
        sql(f'ALTER TABLE {name} FORCE ROW LEVEL SECURITY')
        sql(f'CREATE POLICY accounting_journal_read ON {name} FOR SELECT USING ({access})')
        sql(f'CREATE POLICY accounting_journal_insert ON {name} FOR INSERT WITH CHECK ({access})')
        if table=='journal':sql(f'CREATE POLICY accounting_journal_update ON {name} FOR UPDATE USING ({access}) WITH CHECK ({access})')
    sql('''CREATE FUNCTION public.zentro_journal_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE b public."Accounting_book"; y public."Accounting_financialyear"; BEGIN
      IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Retain journal drafts and their history'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) THEN RAISE EXCEPTION 'Manufacturer Admin context required'; END IF;
      IF NEW.status<>'draft' OR NEW.currency<>'INR' THEN RAISE EXCEPTION 'Only INR drafts are currently enabled'; END IF;
      IF length(btrim(NEW.reference))<3 OR length(btrim(NEW.narration))<10 OR length(NEW.narration)>4000 THEN RAISE EXCEPTION 'Journal reference and detailed narration required'; END IF;
      SELECT * INTO b FROM public."Accounting_book" WHERE id=NEW.book_id AND manufacturer_id=NEW.manufacturer_id FOR UPDATE;
      IF NOT FOUND OR NOT b.active OR b.currency<>NEW.currency THEN RAISE EXCEPTION 'Active matching currency book required'; END IF;
      SELECT * INTO y FROM public."Accounting_financialyear" WHERE id=NEW.financial_year_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
      IF NOT FOUND OR NOT y.active OR y.closed OR NEW.entry_date<y.starts_on OR NEW.entry_date>y.ends_on THEN RAISE EXCEPTION 'Journal must belong to an active open year containing its date'; END IF;
      IF TG_OP='INSERT' THEN
        IF NEW.version<>0 OR NEW.created_by_id::text IS DISTINCT FROM current_setting('zentro.user_id',true) THEN RAISE EXCEPTION 'Journal creator and initial version required'; END IF;
        NEW.created_at=clock_timestamp();
      ELSE
        IF NEW.id<>OLD.id OR NEW.manufacturer_id<>OLD.manufacturer_id OR NEW.book_id<>OLD.book_id OR NEW.currency<>OLD.currency
          OR NEW.created_by_id<>OLD.created_by_id OR NEW.created_at<>OLD.created_at OR NEW.version<>OLD.version+1
          THEN RAISE EXCEPTION 'Journal identity is permanent and version must advance'; END IF;
      END IF;
      NEW.updated_at=clock_timestamp(); RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_journal_line_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE j public."Accounting_journal"; a public."Accounting_account"; BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Journal revision lines are immutable'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) THEN RAISE EXCEPTION 'Manufacturer Admin context required'; END IF;
      SELECT * INTO j FROM public."Accounting_journal" WHERE id=NEW.journal_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
      IF NOT FOUND OR j.version<>NEW.version OR j.status<>'draft' THEN RAISE EXCEPTION 'Lines must match the current draft revision'; END IF;
      IF EXISTS(SELECT 1 FROM public."Accounting_journalevent" e WHERE e.journal_id=NEW.journal_id AND e.version=NEW.version) THEN RAISE EXCEPTION 'A saved revision cannot acquire more lines'; END IF;
      SELECT * INTO a FROM public."Accounting_account" WHERE id=NEW.account_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
      IF NOT FOUND OR NOT a.active OR NOT a.posting_allowed OR a.code<>NEW.account_code OR a.name<>NEW.account_name
        OR length(NEW.description)>1000 THEN RAISE EXCEPTION 'Active posting account and exact account identity snapshot required'; END IF;
      RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_journal_event_guard() RETURNS trigger LANGUAGE plpgsql AS $$
      DECLARE j public."Accounting_journal"; n integer; first_position integer; last_position integer; debit numeric; credit numeric; rows jsonb; expected jsonb; BEGIN
      IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Journal history is append-only'; END IF;
      IF NOT public.zentro_can_access(NEW.manufacturer_id,true) OR NEW.actor_id::text IS DISTINCT FROM current_setting('zentro.user_id',true)
        OR length(btrim(NEW.reason))<10 OR length(NEW.reason)>2000 OR NEW.request_hash !~ '^[0-9a-f]{64}$' THEN RAISE EXCEPTION 'Journal audit actor, reason and request evidence required'; END IF;
      SELECT * INTO j FROM public."Accounting_journal" WHERE id=NEW.journal_id AND manufacturer_id=NEW.manufacturer_id AND book_id=NEW.book_id FOR UPDATE;
      IF NOT FOUND OR j.version<>NEW.version THEN RAISE EXCEPTION 'Journal audit must match current tenant revision'; END IF;
      SELECT count(*),min(position),max(position),sum(l.debit),sum(l.credit),
        jsonb_agg(jsonb_build_object('position',l.position,'account_id',l.account_id,'account_code',l.account_code,'account_name',l.account_name,
          'description',l.description,'debit',l.debit::text,'credit',l.credit::text) ORDER BY l.position)
        INTO n,first_position,last_position,debit,credit,rows FROM public."Accounting_journalline" l WHERE l.journal_id=j.id AND l.version=j.version;
      IF n<2 OR n>500 OR first_position<>1 OR last_position<>n OR debit<=0 OR debit<>credit THEN RAISE EXCEPTION 'Journal requires contiguous balanced debit and credit lines'; END IF;
      expected=jsonb_build_object('id',j.id,'book_id',j.book_id,'financial_year_id',j.financial_year_id,'reference',j.reference,'entry_date',j.entry_date,
        'narration',j.narration,'currency',j.currency,'status',j.status,'version',j.version,'created_by_id',j.created_by_id,'lines',rows,'debit_total',debit::text,'credit_total',credit::text);
      IF NEW.snapshot IS DISTINCT FROM expected THEN RAISE EXCEPTION 'Journal history must capture the exact header, lines and totals'; END IF;
      NEW.created_at=clock_timestamp(); RETURN NEW;
    END $$''')
    sql('''CREATE FUNCTION public.zentro_journal_audit_required() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM public."Accounting_journalevent" e WHERE e.journal_id=NEW.id AND e.version=NEW.version AND e.manufacturer_id=NEW.manufacturer_id AND e.book_id=NEW.book_id)
      THEN RAISE EXCEPTION 'Every journal revision requires exact balanced lines and audit'; END IF;
      RETURN NEW;
    END $$''')
    sql('CREATE TRIGGER accounting_journal_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_journal" FOR EACH ROW EXECUTE FUNCTION public.zentro_journal_guard()')
    sql('CREATE TRIGGER accounting_journal_line_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_journalline" FOR EACH ROW EXECUTE FUNCTION public.zentro_journal_line_guard()')
    sql('CREATE TRIGGER accounting_journal_event_guard BEFORE INSERT OR UPDATE OR DELETE ON "Accounting_journalevent" FOR EACH ROW EXECUTE FUNCTION public.zentro_journal_event_guard()')
    sql('CREATE CONSTRAINT TRIGGER accounting_journal_audit_required AFTER INSERT OR UPDATE ON "Accounting_journal" DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.zentro_journal_audit_required()')
    sql('''DO $$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='zentro_manufacturer_app') THEN
      GRANT SELECT,INSERT,UPDATE ON "Accounting_journal" TO zentro_manufacturer_app;
      GRANT SELECT,INSERT ON "Accounting_journalline","Accounting_journalevent" TO zentro_manufacturer_app;
      GRANT USAGE ON SEQUENCE "Accounting_journal_id_seq","Accounting_journalline_id_seq","Accounting_journalevent_id_seq" TO zentro_manufacturer_app;
    END IF; END $$''')


class Migration(migrations.Migration):
    dependencies=[('Accounting','0003_journal_journalevent_journalline_and_more')]
    operations=[migrations.RunPython(enable,migrations.RunPython.noop)]
