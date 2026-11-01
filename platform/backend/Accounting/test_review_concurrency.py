"""Real separate-connection review races under the restricted PostgreSQL role."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connection,connections,transaction,close_old_connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient
from . import test_reviews as fixtures
from .models import JournalReview,JournalReviewEvent


class ReviewConcurrencyTests(TransactionTestCase):
    configuration=fixtures.JournalReviewTests.configuration
    values=fixtures.JournalReviewTests.values
    create=fixtures.JournalReviewTests.create
    policy=fixtures.JournalReviewTests.policy
    submit=fixtures.JournalReviewTests.submit

    def setUp(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL connections and RLS required')
        self.assertTrue(connection.settings_dict['NAME'].startswith('test_'),'Never bootstrap grants in the working database.')
        fixtures.JournalReviewTests.setUpTestData.__func__(self.__class__);fixtures.JournalReviewTests.setUp(self)
        with connection.cursor() as cursor:cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')

    def compete(self,requests):
        barrier=Barrier(2)
        def attempt(values):
            user,url,payload=values;close_old_connections()
            try:
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
                        cursor.execute("SET LOCAL lock_timeout='10s'")
                        cursor.execute("SET LOCAL statement_timeout='15s'")
                        cursor.execute('SELECT pg_backend_pid(),rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user')
                        pid,superuser,bypass=cursor.fetchone()
                        if superuser or bypass:raise AssertionError('A privileged role cannot prove RLS acceptance.')
                    api=APIClient();api.force_authenticate(user);barrier.wait(timeout=15)
                    response=api.post(url,payload,format='json')
                    return response.status_code,pid,user.pk
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attempt,requests))
        self.assertEqual(len({row[1] for row in results}),2)
        return results

    def test_simultaneous_identical_submission_is_one_review_and_one_audit(self):
        self.policy();draft=self.create();url=self.base+str(draft['id'])+'/review/'
        payload={'journal_version':0,'client_request_id':str(uuid.uuid4()),'reason':'Simultaneous identical review submission must retain one request'}
        results=self.compete([(self.admin,url,payload)]*2)
        self.assertEqual(sorted(row[0] for row in results),[200,201])
        self.assertEqual((JournalReview.objects.count(),JournalReviewEvent.objects.count()),(1,1))

    def test_simultaneous_distinct_votes_require_refresh_before_second_decision(self):
        self.policy(mode='all');review,_=self.submit(self.create())
        url=self.config+f"reviews/{review['id']}/actions/"
        requests=[(member.user,url,{'version':0,'action':'approve','client_request_id':str(uuid.uuid4()),
            'reason':'Independent simultaneous review vote with optimistic version'}) for member in self.reviewers]
        results=self.compete(requests)
        self.assertEqual(sorted(row[0] for row in results),[200,409])
        current=JournalReview.objects.get(pk=review['id'])
        self.assertEqual((current.status,current.version,len(current.votes)),('pending',1,1))
        loser=next(actor for status,_,actor in results if status==409)
        self.api.force_authenticate(next(member.user for member in self.reviewers if member.user_id==loser))
        response=self.api.post(url,{'version':1,'action':'approve','client_request_id':str(uuid.uuid4()),
            'reason':'Refreshed independent reviewer confirms current pending revision'},format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual((response.data['status'],len(response.data['votes'])),('approved',2))
        self.assertEqual(JournalReviewEvent.objects.filter(review_id=review['id']).count(),3)
