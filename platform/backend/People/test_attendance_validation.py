from datetime import datetime, timedelta, timezone
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError
from .attendance_validation import validate_fix, workplace_geometry, distance_metres


class AttendanceGPSValidationTests(SimpleTestCase):
    now=datetime(2026,10,25,6,0,tzinfo=timezone.utc)

    def geometry(self):
        return workplace_geometry('0','0','100','20')

    def fix(self,**changes):
        value={'latitude':'0','longitude':'0','accuracy_metres':'10','captured_at':self.now.isoformat()}
        value.update(changes);return value

    def test_inside_fix_retains_explicit_geometry_and_server_time(self):
        result=validate_fix(self.fix(),self.geometry(),self.now)
        self.assertEqual(result['distance_metres'],'0.000')
        self.assertEqual(result['received_at'],self.now.isoformat())
        self.assertEqual(result['workplace_geometry'],self.geometry())

    def test_outside_and_uncertainty_crossing_boundary_are_rejected(self):
        for latitude,accuracy in [('0.002','1'),('0.00085','10')]:
            with self.subTest(latitude=latitude),self.assertRaises(ValidationError):
                validate_fix(self.fix(latitude=latitude,accuracy_metres=accuracy),self.geometry(),self.now)
        self.assertGreater(distance_metres('.00085',0,0,0),90)

    def test_nonfinite_boolean_missing_and_out_of_range_coordinates_fail(self):
        cases=[('latitude','NaN'),('longitude','Infinity'),('latitude',True),('latitude','91'),
               ('longitude','181'),('latitude',None),('accuracy_metres','-1'),('accuracy_metres','NaN')]
        for field,value in cases:
            with self.subTest(field=field,value=str(value)),self.assertRaises(ValidationError):
                validate_fix(self.fix(**{field:value}),self.geometry(),self.now)

    def test_inaccurate_stale_future_and_naive_fixes_fail(self):
        cases=[self.fix(accuracy_metres='21'),self.fix(captured_at=(self.now-timedelta(seconds=121)).isoformat()),
               self.fix(captured_at=(self.now+timedelta(seconds=16)).isoformat()),
               self.fix(captured_at='2026-10-25T06:00:00'),self.fix(captured_at='invalid')]
        for value in cases:
            with self.subTest(value=value['captured_at']),self.assertRaises(ValidationError):
                validate_fix(value,self.geometry(),self.now)

    def test_client_cannot_supply_distance_or_omit_capture_evidence(self):
        with self.assertRaises(ValidationError):validate_fix(self.fix(distance_metres='0'),self.geometry(),self.now)
        fix=self.fix();fix.pop('captured_at')
        with self.assertRaises(ValidationError):validate_fix(fix,self.geometry(),self.now)

    def test_workplace_bounds_and_accuracy_must_be_explicit_and_consistent(self):
        for values in [('0','0','0','1'),('0','0','100','101'),('0','0',None,'10'),('NaN','0','100','10')]:
            with self.subTest(values=values),self.assertRaises(ValidationError):workplace_geometry(*values)

    def test_antimeridian_and_antipodal_distance_are_finite(self):
        self.assertLess(distance_metres(0,'179.9999',0,'-179.9999'),25)
        self.assertTrue(20000000 < distance_metres(0,0,0,180) < 20100000)
