import uuid
from datetime import timedelta
from django.db import connection,transaction,DatabaseError
from django.utils import timezone
from . import tests as workplaces
from .models import Punch
from core.tenancy import tenant_scope
from django.test import TestCase,TransactionTestCase


class AttendancePunchTests(TestCase):
    payload=workplaces.WorkplaceTests.payload
    create=workplaces.WorkplaceTests.create

    @classmethod
    def setUpTestData(cls):workplaces.WorkplaceTests.setUpTestData.__func__(cls)

    def setUp(self):
        workplaces.WorkplaceTests.setUp(self);self.site=self.create();self.punch_url='/api/Attendance/sites-test/punches/'

    def payload_fix(self,kind='in',**changes):
        values={'kind':kind,'workplace':self.site['id'],'client_request_id':str(uuid.uuid4()),'latitude':'0','longitude':'0','accuracy_metres':'10','captured_at':timezone.now().isoformat()}
        values.update(changes);return values

    def punch(self,kind='in',expected=201,values=None):
        result=self.api.post(self.punch_url,values or self.payload_fix(kind),format='json')
        self.assertEqual(result.status_code,expected,result.data);return result.data

    def test_in_out_idempotent_retry_and_distinct_payload_conflict(self):
        self.api.force_authenticate(self.employee);values=self.payload_fix()
        first=self.punch(values=values);again=self.punch(values=values,expected=200)
        self.assertEqual(first['id'],again['id']);self.punch(expected=409)
        self.punch(values={**values,'accuracy_metres':'11'},expected=409)
        final=self.punch('out');self.assertEqual(first['session'],final['session'])
        self.punch('out',expected=409);self.assertEqual(Punch.objects.count(),2)

    def test_geofence_accuracy_freshness_and_workplace_validation(self):
        self.api.force_authenticate(self.employee)
        for change in [{'latitude':'0.002'},{'accuracy_metres':'21'},{'captured_at':(timezone.now()-timedelta(minutes=3)).isoformat()}]:
            self.punch(values=self.payload_fix(**change),expected=400)
        self.punch(values=self.payload_fix(workplace=999999),expected=404)
        self.assertEqual(Punch.objects.count(),0)

    def test_checkout_uses_original_snapshot_after_deactivation_and_boundary_change(self):
        self.api.force_authenticate(self.employee);first=self.punch()
        self.api.force_authenticate(self.admin)
        change=self.api.patch(self.base+str(self.site['id'])+'/',self.payload(version=0,active=False,latitude='1',longitude='1'),format='json')
        self.assertEqual(change.status_code,200,change.data)
        self.api.force_authenticate(self.employee);final=self.punch('out')
        self.assertEqual(final['workplace']['version'],first['workplace']['version'])
        self.punch(expected=404)

    def test_employee_privacy_admin_reporting_and_own_status(self):
        self.api.force_authenticate(self.admin);self.punch()
        self.api.force_authenticate(self.employee)
        self.assertFalse(self.api.get('/api/Attendance/sites-test/status/').data['open'])
        self.assertEqual(self.api.get(self.punch_url).data['count'],0)
        self.assertEqual(self.api.get(self.punch_url+'?scope=all').status_code,403)
        self.punch();self.assertTrue(self.api.get('/api/Attendance/sites-test/status/').data['open'])
        self.api.force_authenticate(self.admin);self.assertEqual(self.api.get(self.punch_url+'?scope=all').data['count'],2)

    def test_actual_runtime_punch_and_immutable_database_guard(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL guards')
        self.api.force_authenticate(self.employee)
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            self.punch();self.punch('out')
            with tenant_scope(self.employee.pk,self.tenant.pk):self.assertEqual(Punch.objects.count(),2)
            with tenant_scope('',''):self.assertEqual(Punch.objects.count(),0)
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')
        with tenant_scope(self.employee.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():Punch.objects.all().update(kind='out')
            with self.assertRaises(DatabaseError),transaction.atomic():Punch.objects.all().delete()

    def test_database_rejects_forged_outside_geofence(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL guard')
        self.api.force_authenticate(self.employee);first=self.punch();self.punch('out')
        source=Punch.objects.get(pk=first['id'])
        with tenant_scope(self.employee.pk,self.tenant.pk):
            with self.assertRaises(DatabaseError),transaction.atomic():
                Punch.objects.create(manufacturer=self.tenant,employee=source.employee,workplace=source.workplace,
                    kind='in',session=uuid.uuid4(),client_request_id=uuid.uuid4(),request_hash='0'*64,
                    workplace_snapshot=source.workplace_snapshot,latitude=1,longitude=0,accuracy_metres=1,distance_metres=0,captured_at=timezone.now())

    def test_malformed_payload_and_date_boundaries_fail_cleanly(self):
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.post(self.punch_url,[{}],format='json').status_code,400)
        for query in ['?end=0001-01-01','?end=9999-12-31','?scope=invalid','?start=bad']:
            self.assertEqual(self.api.get(self.punch_url+query).status_code,400)

    def test_retry_does_not_require_a_new_gps_fix(self):
        from unittest.mock import patch
        self.api.force_authenticate(self.employee);values=self.payload_fix();first=self.punch(values=values)
        with patch('Attendance.punches.validate_fix',side_effect=AssertionError('Retry must return the recorded result without reacquiring GPS')):
            again=self.punch(values=values,expected=200)
        self.assertEqual(first['id'],again['id'])


class ConcurrentAttendanceTests(TransactionTestCase):
    def test_two_simultaneous_clockins_have_one_winner(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL concurrency')
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connections
        from rest_framework.test import APIClient
        workplaces.WorkplaceTests.setUpTestData.__func__(self.__class__)
        fixture=workplaces.WorkplaceTests(methodName='runTest')
        fixture.admin=self.admin;fixture.setUp();site=fixture.create()
        with connection.cursor() as cursor:cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
        barrier=Barrier(2)
        def attempt():
            try:
                client=APIClient();client.force_authenticate(self.employee);barrier.wait(timeout=10)
                with transaction.atomic():
                    with connections['default'].cursor() as cursor:cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
                    result=client.post('/api/Attendance/sites-test/punches/',{'kind':'in','workplace':site['id'],'client_request_id':str(uuid.uuid4()),'latitude':'0','longitude':'0','accuracy_metres':'10','captured_at':timezone.now().isoformat()},format='json')
                    return result.status_code
            finally:connections['default'].close()
        with ThreadPoolExecutor(max_workers=2) as workers:statuses=list(workers.map(lambda _:attempt(),range(2)))
        self.assertEqual(sorted(statuses),[201,409]);self.assertEqual(Punch.objects.count(),1)
