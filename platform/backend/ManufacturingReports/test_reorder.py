import csv,hashlib,io,uuid
from decimal import Decimal
from unittest import skipUnless
from django.db import connection
from django.test import TestCase
from rest_framework.test import APIClient
from ManufacturingMasters.models import Item
from ManufacturingSupply.models import Location
from ManufacturingSupply import services as stock
from ManufacturingFulfilment import test_shipping as shipping_fixtures
from . import tests as report_fixtures
from .models import ExportEvent


class ReorderTests(TestCase):
    @classmethod
    def setUpTestData(cls):shipping_fixtures.ShippingTests.setUpTestData.__func__(cls)

    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin)
        self.root='/api/Reports/packing-test/'

    def data(self,**params):
        response=self.api.get(self.root+'reorder/',params)
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response['Cache-Control'],'private, no-store')
        return response.data

    def test_all_locations_and_packing_holds_are_counted_once_in_item_unit(self):
        report_fixtures.ReportTests.shipping(self).package()
        Item.objects.filter(pk=self.output_item.pk).update(reorder_level='6.000')
        location=Location.objects.create(manufacturer=self.tenant,code='EXTRA',name='Extra warehouse')
        stock.move_stock(self.tenant,self.admin,self.output_item,location,'',Decimal('3'),'reorder_fixture',uuid.uuid4().hex,'Synthetic additional stock')
        row=self.data(item=self.output_item.pk)['results'][0]
        self.assertEqual(row['quantity'],'7.000');self.assertEqual(row['reserved'],'2.000')
        self.assertEqual(row['available'],'5.000');self.assertEqual(row['threshold_gap'],'1.000')
        self.assertEqual(row['unit'],'NOS');self.assertEqual(row['supply_route'],'make')
        Item.objects.filter(pk=self.output_item.pk).update(reorder_level='5.000')
        self.assertEqual(self.data(item=self.output_item.pk)['count'],0)

    def test_zero_stock_positions_included_but_inactive_service_and_zero_threshold_excluded(self):
        for code,active,item_type,threshold in [('NEVER',True,'raw','4'),('OFF',False,'raw','4'),
                                               ('SERVICE',True,'service','4'),('ZERO',True,'raw','0')]:
            Item.objects.create(manufacturer=self.tenant,code=code,name=code,active=active,item_type=item_type,
                                unit='KG',supply_route='buy',reorder_level=threshold)
        data=self.data()
        self.assertEqual(data['count'],1)
        row=data['results'][0]
        self.assertEqual(row['item_code'],'NEVER');self.assertEqual(row['quantity'],'0.000')
        self.assertEqual(row['threshold_gap'],'4.000')
        self.assertNotIn('start',data['filters'])

    def test_search_pagination_and_inapplicable_filters(self):
        for n in range(12):Item.objects.create(manufacturer=self.tenant,code=f'LOW{n:02}',name='Low stock fixture',
            item_type='raw',unit='KG',supply_route='buy',reorder_level=str(n+1))
        first=self.data(search='LOW');second=self.data(search='LOW',page=2)
        self.assertEqual([row['item_code'] for row in first['results']+second['results']],[f'LOW{n:02}' for n in range(12)])
        self.assertEqual(first['count'],12);self.assertEqual(len(first['results']),10);self.assertEqual(len(second['results']),2)
        self.assertFalse({row['id'] for row in first['results']} & {row['id'] for row in second['results']})
        for values in [{'start':'2026-01-01'},{'location':self.store.pk},{'lot':'X'},{'variance_only':False},{'page_size':9}]:
            self.assertEqual(self.api.get(self.root+'reorder/',values).status_code,400)

    def test_export_is_audited_and_employees_cannot_bulk_export(self):
        Item.objects.filter(pk=self.raw.pk).update(reorder_level='2')
        response=self.api.post(self.root+'reorder/export/',{},format='json')
        self.assertEqual(response.status_code,200,response.data if hasattr(response,'data') else '')
        event=ExportEvent.objects.get();self.assertEqual(event.report,'reorder')
        self.assertEqual(event.sha256,hashlib.sha256(response.content).hexdigest())
        rows=list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(event.row_count,len(rows)-1)
        self.api.force_authenticate(self.employee)
        self.data()
        self.assertEqual(self.api.post(self.root+'reorder/export/',{},format='json').status_code,403)

    @skipUnless(connection.vendor=='postgresql','PostgreSQL RLS required')
    def test_restricted_role_cannot_see_foreign_items_or_stock(self):
        foreign=Item.objects.create(manufacturer=self.other_tenant,code='PRIVATE',name='Foreign low stock',
            item_type='raw',unit='KG',supply_route='buy',reorder_level='99')
        Item.objects.filter(pk=self.raw.pk).update(reorder_level='2')
        role='reorder_test_'+uuid.uuid4().hex[:12]
        with connection.cursor() as c:
            c.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS')
            c.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
            c.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {role}')
            c.execute(f'SET LOCAL ROLE {role}')
        try:
            self.assertTrue(all(row['item_code']!='PRIVATE' for row in self.data()['results']))
            self.assertEqual(self.api.get(self.root+'reorder/',{'item':foreign.pk}).status_code,404)
            self.assertEqual(self.api.get('/api/Reports/packing-other/reorder/').status_code,404)
        finally:
            with connection.cursor() as c:c.execute('RESET ROLE')
