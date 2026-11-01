"""Read-only financial reports, with page and totals from one PostgreSQL snapshot."""
from django.db import connection


def report(ctes,params,page,size):
    # Caller SQL defines records, filtered, summary and an ordinal sort column.
    # Clamp out-of-range pages inside the same statement as rows/totals/counts.
    query=ctes+''', counts AS (SELECT count(*) AS row_count FROM filtered),
      bounds AS (SELECT row_count,GREATEST(1,(row_count+%s-1)/%s) AS page_count FROM counts),
      chosen AS (SELECT *,LEAST(%s,page_count) AS page_number FROM bounds),
      numbered AS (SELECT *,row_number() OVER(ORDER BY ordinal) AS row_number FROM filtered)
      SELECT summary.*,chosen.*,numbered.* FROM summary CROSS JOIN chosen
      LEFT JOIN numbered ON row_number>(page_number-1)*%s AND row_number<=page_number*%s
      ORDER BY row_number'''
    with connection.cursor() as cursor:
        cursor.execute(query,[*params,size,size,page,size,size])
        columns=[item[0] for item in cursor.description]
        rows=[dict(zip(columns,row)) for row in cursor.fetchall()]
    first=rows[0]
    summary={key[8:]:value for key,value in first.items() if key.startswith('summary_')}
    results=[{key:value for key,value in row.items() if not key.startswith('summary_') and
        key not in ['row_count','page_count','page_number','row_number','ordinal']} for row in rows if row['record_id'] is not None]
    for row in results:row['id']=row.pop('record_id')
    return {'results':results,'count':first['row_count'],'page':first['page_number'],
        'pages':first['page_count'],'page_size':size,'totals':summary}


def entries(manufacturer,book,start,end,search,page,size):
    return report('''WITH records AS (
      SELECT e.id AS record_id,row_number() OVER(ORDER BY e.entry_date DESC,e.id DESC) AS ordinal,e.entry_date,e.reference,e.narration,e.debit_total,e.credit_total,
        e.source_review_id,e.source_review_version,e.reverses_id,reverse.id AS reversal_id,reverse.entry_date AS reversal_date,
        jsonb_array_length(e.review_snapshot->'source_snapshot'->'journal'->'lines') AS line_count,
        CASE WHEN e.reverses_id IS NULL THEN 'original' ELSE 'reversal' END AS kind
      FROM "Accounting_ledgerentry" e LEFT JOIN "Accounting_ledgerentry" reverse
        ON reverse.reverses_id=e.id AND reverse.manufacturer_id=e.manufacturer_id AND reverse.book_id=e.book_id
      WHERE e.manufacturer_id=%s AND e.book_id=%s AND e.entry_date BETWEEN %s AND %s),
      filtered AS (SELECT * FROM records WHERE position(lower(%s) in lower(reference))>0 OR position(lower(%s) in lower(narration))>0),
      summary AS (SELECT count(*) AS summary_entries,COALESCE(sum(debit_total),0) AS summary_debit,
        COALESCE(sum(credit_total),0) AS summary_credit FROM records)''',
        [manufacturer,book,start,end,search,search],page,size)


def statement(manufacturer,book,account,start,end,page,size):
    return report('''WITH source AS (
      SELECT l.id AS record_id,e.id AS entry_id,e.entry_date,e.reference,e.narration,l.position,l.account_code,l.account_name,
        l.description,l.debit,l.credit,e.reverses_id,reverse.id AS reversal_id,reverse.entry_date AS reversal_date
      FROM "Accounting_ledgerline" l JOIN "Accounting_ledgerentry" e
        ON e.id=l.entry_id AND e.manufacturer_id=l.manufacturer_id AND e.book_id=l.book_id
      LEFT JOIN "Accounting_ledgerentry" reverse
        ON reverse.reverses_id=e.id AND reverse.manufacturer_id=e.manufacturer_id AND reverse.book_id=e.book_id
      WHERE l.manufacturer_id=%s AND l.book_id=%s AND l.account_id=%s AND e.entry_date<=%s),
      opening AS (SELECT COALESCE(sum(debit-credit) FILTER(WHERE entry_date<%s),0) AS amount FROM source),
      records AS (SELECT source.*,row_number() OVER(ORDER BY entry_date,entry_id,position) AS ordinal,
        opening.amount+sum(debit-credit) OVER(ORDER BY entry_date,entry_id,position ROWS UNBOUNDED PRECEDING) AS running_balance
        FROM source CROSS JOIN opening WHERE entry_date>=%s),
      filtered AS (SELECT * FROM records),
      summary AS (SELECT (SELECT amount FROM opening) AS summary_opening,
        COALESCE(sum(debit),0) AS summary_debit,COALESCE(sum(credit),0) AS summary_credit,
        (SELECT amount FROM opening)+COALESCE(sum(debit-credit),0) AS summary_closing FROM records)''',
        [manufacturer,book,account,end,start,start],page,size)


def trial_balance(manufacturer,book,start,end,search,include_zero,page,size):
    return report('''WITH amounts AS (
      SELECT l.account_id,COALESCE(sum(l.debit-l.credit) FILTER(WHERE e.entry_date<%s),0) AS opening,
        COALESCE(sum(l.debit) FILTER(WHERE e.entry_date>=%s),0) AS debit,
        COALESCE(sum(l.credit) FILTER(WHERE e.entry_date>=%s),0) AS credit
      FROM "Accounting_ledgerline" l JOIN "Accounting_ledgerentry" e
        ON e.id=l.entry_id AND e.manufacturer_id=l.manufacturer_id AND e.book_id=l.book_id
      WHERE l.manufacturer_id=%s AND l.book_id=%s AND e.entry_date<=%s GROUP BY l.account_id),
      records AS (SELECT a.id AS record_id,row_number() OVER(ORDER BY a.code,a.id) AS ordinal,
        a.code,a.name,a.account_type,a.active,a.posting_allowed,
        COALESCE(amounts.opening,0) AS opening,COALESCE(amounts.debit,0) AS debit,COALESCE(amounts.credit,0) AS credit,
        COALESCE(amounts.opening+amounts.debit-amounts.credit,0) AS closing
      FROM "Accounting_account" a LEFT JOIN amounts ON amounts.account_id=a.id
      WHERE a.manufacturer_id=%s AND a.book_id=%s),
      filtered AS (SELECT * FROM records WHERE (position(lower(%s) in lower(code))>0 OR position(lower(%s) in lower(name))>0)
        AND (%s OR opening<>0 OR debit<>0 OR credit<>0 OR closing<>0)),
      summary AS (SELECT count(*) AS summary_accounts,
        COALESCE(sum(GREATEST(opening,0)),0) AS summary_opening_debit,COALESCE(sum(GREATEST(-opening,0)),0) AS summary_opening_credit,
        COALESCE(sum(debit),0) AS summary_debit,COALESCE(sum(credit),0) AS summary_credit,
        COALESCE(sum(GREATEST(closing,0)),0) AS summary_closing_debit,COALESCE(sum(GREATEST(-closing,0)),0) AS summary_closing_credit
      FROM records)''',[start,start,start,manufacturer,book,end,manufacturer,book,search,search,include_zero],page,size)
