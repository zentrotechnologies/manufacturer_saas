from core.testing import licensed_manufacturer
import uuid
from unittest import skipUnless
from django.contrib.auth import get_user_model
from django.db import connection, transaction, DatabaseError
from django.test import TestCase
from rest_framework.test import APIClient
from .models import Manufacturer, Membership, WorkOrder, OrderEvent
from .tenancy import tenant_scope, set_context


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL RLS requires PostgreSQL')
class PostgreSQLIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.role = 'zentro_test_' + uuid.uuid4().hex[:16]
        User = get_user_model()
        cls.barge_user = User.objects.create_user(username='barge-rls')
        cls.aircare_user = User.objects.create_user(username='aircare-rls')
        cls.platform = User.objects.create_superuser(username='platform-rls')
        cls.barge = licensed_manufacturer(name='Barge', slug='barge-rls', industry='Cranes')
        cls.aircare = licensed_manufacturer(name='Aircare', slug='aircare-rls', industry='Coolers')
        Membership.objects.create(user=cls.barge_user, manufacturer=cls.barge, role='admin')
        Membership.objects.create(user=cls.aircare_user, manufacturer=cls.aircare, role='admin')
        cls.barge_order = WorkOrder.objects.create(manufacturer=cls.barge, reference='B1', customer='B', product='Crane', stages=['Enquiry'])
        cls.aircare_order = WorkOrder.objects.create(manufacturer=cls.aircare, reference='A1', customer='A', product='Cooler', stages=['Enquiry'])
        with connection.cursor() as cursor:
            cursor.execute(f'CREATE ROLE {cls.role} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS')
            cursor.execute(f'GRANT USAGE ON SCHEMA public TO {cls.role}')
            cursor.execute(f'GRANT SELECT ON auth_user, core_membership, core_manufacturer, core_rolepermissionpolicy, core_manufacturerrole, core_manufacturerentitlement TO {cls.role}')
            cursor.execute(f'GRANT SELECT ON "Commercial_document" TO {cls.role}')
            cursor.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON core_workorder TO {cls.role}')
            cursor.execute(f'GRANT SELECT, INSERT ON core_orderevent TO {cls.role}')
            cursor.execute(f'GRANT USAGE, SELECT ON SEQUENCE core_workorder_id_seq, core_orderevent_id_seq TO {cls.role}')

    def setUp(self):
        with connection.cursor() as cursor:
            cursor.execute(f'SET LOCAL ROLE {self.role}')
        set_context()

    def tearDown(self):
        with connection.cursor() as cursor:
            cursor.execute('RESET ROLE')

    def test_missing_context_is_denied(self):
        self.assertEqual(WorkOrder.objects.count(), 0)
        self.assertEqual(OrderEvent.objects.count(), 0)
        with self.assertRaises(DatabaseError), transaction.atomic():
            WorkOrder.objects.create(manufacturer=self.barge, reference='Denied', customer='B', product='Crane', stages=['Enquiry'])

    def test_unfiltered_queries_only_see_own_manufacturer(self):
        with tenant_scope(self.barge_user.pk, self.barge.pk):
            self.assertEqual(list(WorkOrder.objects.values_list('reference', flat=True)), ['B1'])
        with tenant_scope(self.aircare_user.pk, self.aircare.pk):
            self.assertEqual(list(WorkOrder.objects.values_list('reference', flat=True)), ['A1'])
        self.assertEqual(WorkOrder.objects.count(), 0)

    def test_forged_tenant_context_without_membership_is_denied(self):
        with tenant_scope(self.barge_user.pk, self.aircare.pk):
            self.assertEqual(WorkOrder.objects.count(), 0)

    def test_platform_superuser_has_no_database_business_bypass(self):
        with tenant_scope(self.platform.pk, self.barge.pk):
            self.assertEqual(WorkOrder.objects.count(), 0)

    def test_cross_manufacturer_insert_and_update_are_denied(self):
        with tenant_scope(self.barge_user.pk, self.barge.pk):
            with self.assertRaises(DatabaseError), transaction.atomic():
                WorkOrder.objects.create(manufacturer=self.aircare, reference='Denied', customer='A', product='Cooler', stages=['Enquiry'])
            with self.assertRaises(DatabaseError), transaction.atomic():
                WorkOrder.objects.filter(pk=self.barge_order.pk).update(manufacturer=self.aircare)

    def test_events_validate_order_and_actor_and_cannot_be_edited(self):
        with tenant_scope(self.barge_user.pk, self.barge.pk):
            event = OrderEvent.objects.create(order=self.barge_order, actor=self.barge_user, stage='Enquiry')
            with self.assertRaises(DatabaseError), transaction.atomic():
                OrderEvent.objects.create(order=self.aircare_order, actor=self.barge_user, stage='Forged')
            with self.assertRaises(DatabaseError), transaction.atomic():
                OrderEvent.objects.create(order=self.barge_order, actor=self.aircare_user, stage='Forged')
            with self.assertRaises(DatabaseError), transaction.atomic():
                OrderEvent.objects.filter(pk=event.pk).update(stage='Tampered')

    def test_inactive_membership_is_denied(self):
        # Test fixture setup uses the owner; runtime role cannot edit memberships.
        with connection.cursor() as cursor:
            cursor.execute('RESET ROLE')
        Membership.objects.filter(user=self.barge_user).update(active=False)
        with connection.cursor() as cursor:
            cursor.execute(f'SET LOCAL ROLE {self.role}')
        with tenant_scope(self.barge_user.pk, self.barge.pk):
            self.assertEqual(WorkOrder.objects.count(), 0)

    def test_api_applies_context_for_restricted_role(self):
        api = APIClient()
        api.force_authenticate(self.barge_user)
        response = api.get('/api/workspace/barge-rls/orders/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(api.get('/api/workspace/aircare-rls/orders/').status_code, 404)

    def test_employee_can_read_but_cannot_write_orders(self):
        with connection.cursor() as cursor:
            cursor.execute('RESET ROLE')
        Membership.objects.filter(user=self.barge_user).update(role='employee')
        with connection.cursor() as cursor:
            cursor.execute(f'SET LOCAL ROLE {self.role}')
        with tenant_scope(self.barge_user.pk, self.barge.pk):
            self.assertEqual(WorkOrder.objects.count(), 1)
            self.assertEqual(WorkOrder.objects.filter(pk=self.barge_order.pk).update(customer='Unauthorized'), 0)
            with self.assertRaises(DatabaseError), transaction.atomic():
                WorkOrder.objects.create(manufacturer=self.barge, reference='Denied', customer='B', product='Crane', stages=['Enquiry'])
