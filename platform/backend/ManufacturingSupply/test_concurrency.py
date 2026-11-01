"""Real separate-connection JWT/RLS stock-posting races in a disposable database."""
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from psycopg2 import sql
from django.contrib.auth import get_user_model
from django.db import connection,connections,transaction,close_old_connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient
from core.jwt import issue_token
from core.models import Membership
from . import tests as fixtures
from .models import Balance,Document,Event,Movement


@skipUnless(connection.vendor=='postgresql','Separate PostgreSQL connections and RLS required')
class SupplyPostingConcurrencyTests(TransactionTestCase):
    create=fixtures.SupplyTests.create
    action=fixtures.SupplyTests.action
    approve=fixtures.SupplyTests.approve
    purchase=fixtures.SupplyTests.purchase
    receipt=fixtures.SupplyTests.receipt
    adjustment=fixtures.SupplyTests.adjustment

    def setUp(self):
        self.assertTrue(connection.settings_dict['NAME'].startswith('test_'),'Never bootstrap grants in a working database.')
        fixtures.SupplyTests.setUpTestData.__func__(self)
        fixtures.SupplyTests.setUp(self)
        second=get_user_model().objects.create_user(username='supply-second-admin')
        Membership.objects.create(user=second,manufacturer=self.tenant,role='admin')
        self.tokens=[issue_token(user) for user in [self.admin,second]]
        # Reproduce inspected application grants only in this disposable test DB.
        grants=json.loads((Path(__file__).resolve().parents[1]/'core/runtime_test_grants.json').read_text(encoding='utf-8'))
        with connection.cursor() as cursor:
            for table,privilege in grants['tables']:
                self.assertIn(privilege,{'SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'})
                cursor.execute(sql.SQL('GRANT {} ON TABLE {} TO zentro_manufacturer_app').format(sql.SQL(privilege),sql.Identifier(table)))
            for table,column,privilege in grants['columns']:
                self.assertIn(privilege,{'SELECT','INSERT','UPDATE','REFERENCES'})
                cursor.execute(sql.SQL('GRANT {} ({}) ON TABLE {} TO zentro_manufacturer_app').format(sql.SQL(privilege),sql.Identifier(column),sql.Identifier(table)))
            for sequence,privilege in grants['sequences']:
                self.assertIn(privilege,{'SELECT','UPDATE','USAGE'})
                cursor.execute(sql.SQL('GRANT {} ON SEQUENCE {} TO zentro_manufacturer_app').format(sql.SQL(privilege),sql.Identifier(sequence)))

    def compete(self,documents):
        barrier=Barrier(2)
        def worker(pair):
            token,document=pair
            close_old_connections()
            try:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
                        cursor.execute("SET LOCAL lock_timeout='10s'")
                        cursor.execute("SET LOCAL statement_timeout='15s'")
                        cursor.execute('SELECT pg_backend_pid(),rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user')
                        pid,superuser,bypass=cursor.fetchone()
                        if superuser or bypass:raise AssertionError('A privileged role cannot establish RLS race acceptance.')
                    client=APIClient();client.credentials(HTTP_AUTHORIZATION='Bearer '+token)
                    barrier.wait(timeout=15)
                    result=client.post(self.base+str(document['id'])+'/actions/',
                        {'version':document['version'],'action':'post','reason':'Separate-connection concurrent posting acceptance'},format='json')
                    return result.status_code,pid
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(worker,zip(self.tokens,documents)))
        self.assertEqual(len({pid for _,pid in results}),2,'Both attempts must use separate PostgreSQL connections.')
        return sorted(status for status,_ in results)

    def test_two_receipts_cannot_exceed_the_same_purchase_order(self):
        purchase=self.purchase(quantity='10')
        receipts=[self.approve(self.receipt(purchase,quantity='6',accepted='6')) for _ in range(2)]
        self.assertEqual(self.compete(receipts),[200,400])
        self.assertEqual(Balance.objects.get(manufacturer=self.tenant,item=self.item).quantity,6)
        self.assertEqual(Movement.objects.filter(document_id__in=[r['id'] for r in receipts]).count(),1)
        self.assertEqual(Event.objects.filter(document_id__in=[r['id'] for r in receipts],action='posted').count(),1)
        self.assertEqual(Document.objects.filter(pk__in=[r['id'] for r in receipts],status='approved').count(),1)
        remaining=self.api.get(self.base+str(purchase['id'])+'/').data['lines'][0]['remaining_quantity']
        self.assertEqual(str(remaining),'4.000')

    def test_simultaneous_duplicate_post_creates_one_movement_and_one_event(self):
        purchase=self.purchase()
        receipt=self.approve(self.receipt(purchase))
        self.assertEqual(self.compete([receipt,receipt]),[200,409])
        self.assertEqual(Balance.objects.get(manufacturer=self.tenant,item=self.item).quantity,10)
        self.assertEqual(Movement.objects.filter(document_id=receipt['id']).count(),1)
        self.assertEqual(Event.objects.filter(document_id=receipt['id'],action='posted').count(),1)
        latest=self.api.get(self.base+str(receipt['id'])+'/').data
        replay=self.action(latest,'post')
        self.assertEqual(replay['version'],latest['version'])
        self.assertEqual(Movement.objects.filter(document_id=receipt['id']).count(),1)

    def test_competing_stock_decreases_cannot_make_quantity_negative(self):
        self.action(self.approve(self.adjustment(quantity='10')),'post')
        documents=[self.approve(self.adjustment(quantity='8',direction='decrease')) for _ in range(2)]
        self.assertEqual(self.compete(documents),[200,400])
        balance=Balance.objects.get(manufacturer=self.tenant,item=self.item)
        self.assertEqual(balance.quantity,2);self.assertEqual(balance.reserved,0)
        self.assertEqual(Movement.objects.filter(document_id__in=[r['id'] for r in documents]).count(),1)
        self.assertEqual(Event.objects.filter(document_id__in=[r['id'] for r in documents],action='posted').count(),1)

    def test_concurrent_foreign_actor_cannot_post_another_tenants_receipt(self):
        purchase=self.purchase()
        receipt=self.approve(self.receipt(purchase))
        self.tokens[1]=issue_token(self.other)
        self.assertEqual(self.compete([receipt,receipt]),[200,404])
        self.assertEqual(Balance.objects.get(manufacturer=self.tenant,item=self.item).quantity,10)
        self.assertEqual(Balance.objects.filter(manufacturer=self.other_tenant).count(),0)
        self.assertEqual(Event.objects.filter(document_id=receipt['id'],action='posted').count(),1)
        self.assertFalse(Event.objects.filter(document_id=receipt['id'],actor=self.other).exists())
