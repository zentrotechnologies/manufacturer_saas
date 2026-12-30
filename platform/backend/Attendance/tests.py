from django.contrib.auth import get_user_model
from django.db import connection,transaction,DatabaseError
from django.test import TestCase
from rest_framework.test import APIClient
from core.testing import licensed_manufacturer
from core.models import Membership
from core.tenancy import tenant_scope
from .models import Workplace,WorkplaceEvent


class WorkplaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=get_user_model().objects.create_user(username='site-admin')
        cls.employee=get_user_model().objects.create_user(username='site-employee')
        cls.other=get_user_model().objects.create_user(username='site-other')
        cls.platform=get_user_model().objects.create_user(username='site-platform',is_superuser=True)
        cls.tenant=licensed_manufacturer(name='Workplace fixture',slug='sites-test',industry='Manufacturing')
        cls.foreign=licensed_manufacturer(name='Other site fixture',slug='sites-other',industry='Manufacturing')
        for user,tenant,role in [(cls.admin,cls.tenant,'admin'),(cls.employee,cls.tenant,'employee'),(cls.other,cls.foreign,'admin')]:Membership.objects.create(user=user,manufacturer=tenant,role=role)

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.base='/api/Attendance/sites-test/workplaces/'

    def payload(self,**changes):
        values={'name':'Synthetic factory','address':'Synthetic workplace address','latitude':'0.000000','longitude':'0.000000','radius_metres':'100.00','maximum_accuracy_metres':'20.00','active':True,'reason':'Configure synthetic workplace for GPS validation'}
        values.update(changes);return values

    def create(self):
        result=self.api.post(self.base,self.payload(),format='json');self.assertEqual(result.status_code,201,result.data);return result.data

    def test_create_update_stale_version_and_exact_history(self):
        site=self.create();url=self.base+str(site['id'])+'/'
        updated=self.api.patch(url,self.payload(version=site['version'],radius_metres='150.00'),format='json')
        self.assertEqual(updated.status_code,200,updated.data)
        self.assertEqual(self.api.patch(url,self.payload(version=0),format='json').status_code,409)
        events=self.api.get(url+'history/').data
        self.assertEqual(events['count'],2)
        self.assertEqual(events['results'][0]['snapshot']['radius_metres'],'150.00')
        self.assertEqual(events['results'][1]['snapshot']['radius_metres'],'100.00')

    def test_duplicate_invalid_and_unknown_fields_leave_no_partial_history(self):
        self.create();self.assertEqual(self.api.post(self.base,self.payload(name='SYNTHETIC FACTORY'),format='json').status_code,409)
        for changes in [{'radius_metres':'0'},{'maximum_accuracy_metres':'101'},{'latitude':'NaN'},{'name':'x'},{'reason':'x'*2001},{'unexpected':True}]:
            self.assertEqual(self.api.post(self.base,self.payload(**changes),format='json').status_code,400)
        self.assertEqual(WorkplaceEvent.objects.count(),1)

    def test_employee_redaction_active_filter_and_platform_no_bypass(self):
        site=self.create();url=self.base+str(site['id'])+'/'
        self.api.force_authenticate(self.employee)
        self.assertNotIn('latitude',self.api.get(url).data)
        self.assertEqual(self.api.post(self.base,self.payload(),format='json').status_code,403)
        self.assertEqual(self.api.get(url+'history/').status_code,403)
        for user in [self.other,self.platform]:
            self.api.force_authenticate(user);self.assertEqual(self.api.get(url).status_code,404)
        self.api.force_authenticate(self.admin)
        self.assertEqual(self.api.patch(url,self.payload(version=0,active=False),format='json').status_code,200)
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.get(self.base).data['count'],0)
        self.assertEqual(self.api.get(url).status_code,404)

    def test_database_history_and_required_audit_guards(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL guards')
        site=self.create()
        with tenant_scope(self.admin.pk,self.tenant.pk):
            for operation in [lambda:WorkplaceEvent.objects.filter(workplace_id=site['id']).update(reason='rewrite history'),lambda:WorkplaceEvent.objects.all().delete()]:
                with self.assertRaises(DatabaseError),transaction.atomic():operation()
            with self.assertRaises(DatabaseError),transaction.atomic():
                Workplace.objects.filter(pk=site['id']).update(name='Unaudited site change',version=1)
                with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')

    def test_actual_restricted_role_can_configure_but_unscoped_sees_nothing(self):
        if connection.vendor!='postgresql':self.skipTest('PostgreSQL RLS')
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_membership,core_manufacturer TO zentro_manufacturer_app')
            cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
        try:
            site=self.create()
            self.assertEqual(self.api.get(self.base+str(site['id'])+'/history/').data['count'],1)
            with tenant_scope('',''):self.assertEqual(Workplace.objects.count(),0)
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')
