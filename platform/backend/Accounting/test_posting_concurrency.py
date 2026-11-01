"""Separate restricted PostgreSQL connections verify exactly-once ledger facts."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connection,connections,close_old_connections,transaction
from django.test import TransactionTestCase
from rest_framework.test import APIClient
from . import test_posting as fixtures
from .models import LedgerEntry,LedgerLine


class PostingConcurrencyTests(TransactionTestCase):
    configuration=fixtures.ManualPostingTests.configuration
    values=fixtures.ManualPostingTests.values
    create=fixtures.ManualPostingTests.create
    policy=fixtures.ManualPostingTests.policy
    submit=fixtures.ManualPostingTests.submit
    decide=fixtures.ManualPostingTests.decide
    post_values=fixtures.ManualPostingTests.post_values
    reversal_values=fixtures.ManualPostingTests.reversal_values
    post=fixtures.ManualPostingTests.post

    def setUp(self):
        if connection.vendor!='postgresql':self.skipTest('Separate PostgreSQL connections required')
        self.assertTrue(connection.settings_dict['NAME'].startswith('test_'),'Never bootstrap grants in a working database.')
        fixtures.ManualPostingTests.setUpTestData.__func__(self.__class__)
        fixtures.ManualPostingTests.setUp(self)
        with connection.cursor() as cursor:cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')

    def compete(self,url,payloads):
        barrier=Barrier(2)
        def worker(payload):
            close_old_connections()
            try:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
                        cursor.execute("SET LOCAL lock_timeout='10s'");cursor.execute("SET LOCAL statement_timeout='15s'")
                        cursor.execute('SELECT pg_backend_pid(),rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user')
                        pid,superuser,bypass=cursor.fetchone()
                        if superuser or bypass:raise AssertionError('Privileged connections cannot prove runtime race acceptance.')
                    api=APIClient();api.force_authenticate(self.admin);barrier.wait(timeout=15)
                    response=api.post(url,payload,format='json')
                    return response.status_code,pid,response.data.get('replayed') if isinstance(response.data,dict) else None
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(worker,payloads))
        self.assertEqual(len({row[1] for row in results}),2)
        return results

    def test_simultaneous_identical_posting_replays_one_original(self):
        values=self.post_values();results=self.compete(self.post_url,[values,values])
        self.assertEqual(sorted(row[0] for row in results),[200,200])
        self.assertEqual(sorted(row[2] for row in results),[False,True])
        self.assertEqual((LedgerEntry.objects.count(),LedgerLine.objects.count()),(1,3))

    def test_distinct_actions_cannot_post_one_approved_source_twice(self):
        results=self.compete(self.post_url,[self.post_values(),self.post_values()])
        self.assertEqual(sorted(row[0] for row in results),[200,409])
        self.assertEqual((LedgerEntry.objects.count(),LedgerLine.objects.count()),(1,3))

    def test_simultaneous_reversal_has_one_retained_link_and_swapped_lines(self):
        original=self.post()['entry'];url=self.root+f"entries/{original['id']}/reverse/"
        results=self.compete(url,[self.reversal_values(),self.reversal_values(reference='REV-OTHER-ACTOR-REQUEST')])
        self.assertEqual(sorted(row[0] for row in results),[200,409])
        self.assertEqual(LedgerEntry.objects.filter(reverses_id=original['id']).count(),1)
        self.assertEqual((LedgerEntry.objects.count(),LedgerLine.objects.count()),(2,6))
