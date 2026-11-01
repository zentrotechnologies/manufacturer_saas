from datetime import timedelta
from django.db import connection
from django.test import TestCase
from django.utils import timezone
from . import test_punches as fixtures
from .models import Punch
from .reports import session_record


class AttendanceSessionTests(TestCase):
    payload=fixtures.AttendancePunchTests.payload
    create=fixtures.AttendancePunchTests.create
    payload_fix=fixtures.AttendancePunchTests.payload_fix
    punch=fixtures.AttendancePunchTests.punch
    setUp=fixtures.AttendancePunchTests.setUp

    @classmethod
    def setUpTestData(cls):fixtures.AttendancePunchTests.setUpTestData.__func__(cls)

    def get_sessions(self,**params):
        result=self.api.get('/api/Attendance/sites-test/sessions/',params)
        self.assertEqual(result.status_code,200,result.data);return result.data

    def test_pairs_one_closed_and_one_open_without_duplicate_rows(self):
        self.api.force_authenticate(self.employee)
        first=self.punch();end=self.punch('out');second=self.punch()
        data=self.get_sessions();self.assertEqual(data['count'],2)
        opened,closed=data['results'];self.assertEqual(opened['arrival_id'],second['id'])
        self.assertEqual(opened['status'],'open');self.assertIsNone(opened['elapsed_seconds'])
        self.assertEqual(closed['arrival_id'],first['id']);self.assertEqual(closed['departure_id'],end['id'])
        self.assertEqual(closed['status'],'closed');self.assertGreaterEqual(closed['elapsed_seconds'],0)
        self.assertNotIn('latitude',closed);self.assertNotIn('longitude',closed['workplace'])

    def test_employee_private_and_admin_all_scope(self):
        self.punch();self.punch('out');self.api.force_authenticate(self.employee);self.punch()
        self.assertEqual(self.get_sessions()['count'],1)
        self.assertEqual(self.api.get('/api/Attendance/sites-test/sessions/?scope=all').status_code,403)
        self.api.force_authenticate(self.admin);self.assertEqual(self.get_sessions(scope='all')['count'],2)
        self.api.force_authenticate(self.other);self.assertEqual(self.api.get('/api/Attendance/sites-test/sessions/').status_code,404)

    def test_date_period_selects_arrivals_and_validates_boundaries(self):
        self.punch();self.punch('out');day=timezone.localdate()-timedelta(days=1)
        self.assertEqual(self.get_sessions(start=str(day),end=str(day))['count'],0)
        self.assertEqual(self.get_sessions()['count'],1)
        for query in ['?end=0001-01-01','?start=bad','?scope=invalid']:
            self.assertEqual(self.api.get('/api/Attendance/sites-test/sessions/'+query).status_code,400)

    def test_recorded_interval_and_time_conflict_are_explicit(self):
        first=self.punch();arrival=Punch.objects.select_related('employee__user').get(pk=first['id'])
        arrival.departure_id=999;arrival.departure_at=arrival.received_at+timedelta(seconds=125)
        self.assertEqual(session_record(arrival)['elapsed_seconds'],125)
        arrival.departure_at=arrival.received_at-timedelta(seconds=1)
        result=session_record(arrival);self.assertEqual(result['status'],'time_conflict');self.assertIsNone(result['elapsed_seconds'])

    def test_actual_restricted_role_report(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL role')
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            self.api.force_authenticate(self.employee);self.punch();self.punch('out')
            data=self.get_sessions();self.assertEqual(data['count'],1);self.assertEqual(data['results'][0]['status'],'closed')
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')
