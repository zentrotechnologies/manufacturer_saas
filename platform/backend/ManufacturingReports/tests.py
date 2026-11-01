import csv,hashlib,io,uuid
from decimal import Decimal
from datetime import timedelta,datetime,time
from unittest import skipUnless
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.db import connection,transaction,DatabaseError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from core.tenancy import tenant_scope,set_context
from ManufacturingMasters.models import Item
from ManufacturingSupply.models import Balance,Movement,Location
from ManufacturingSupply import services as stock
from ManufacturingFulfilment import test_shipping as shipping_fixtures
from ManufacturingFulfilment import tests as packing_fixtures
from .models import ExportEvent


class ReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):shipping_fixtures.ShippingTests.setUpTestData.__func__(cls)
    def setUp(self):
        self.api=APIClient();self.api.force_authenticate(self.admin);self.root='/api/Reports/packing-test/'
    def report_data(self,name='stock',**params):
        r=self.api.get(self.root+name+'/',params);self.assertEqual(r.status_code,200,r.data);return r.data
    def shipping(self):
        f=shipping_fixtures.ShippingTests(methodName='runTest')
        for key in ['admin','employee','other','tenant','other_tenant','raw','output_item','store','order','order_line','report','balance']:setattr(f,key,getattr(self,key))
        f.setUp();self.addCleanup(f.doCleanups);return f
    def test_stock_reconciles_posted_ledger_and_packing_holds_without_join_multiplication(self):
        f=self.shipping();f.package()
        data=self.report_data();row=next(r for r in data['results'] if r['item_code']=='COOLER')
        self.assertEqual(row['quantity'],'4.000');self.assertEqual(row['packing_held'],'2.000');self.assertEqual(row['reserved'],'2.000')
        self.assertEqual(row['available'],'2.000');self.assertEqual(row['quantity_difference'],'0.000');self.assertEqual(row['hold_difference'],'0.000')
        self.assertEqual(self.report_data(variance_only='true')['count'],0)
        self.assertEqual(Decimal(row['opening'])+Decimal(row['incoming'])-Decimal(row['outgoing']),Decimal(row['closing']))
    def test_historical_period_boundaries_use_manufacturer_timezone_and_keep_current_separate(self):
        item=Item.objects.create(manufacturer=self.tenant,code='PERIOD',name='Historical fixture',unit='KG',item_type='raw',supply_route='buy')
        day=timezone.localdate()-timedelta(days=3);start=timezone.make_aware(datetime.combine(day,time.min))
        for moment,quantity in [(start-timedelta(seconds=1),'7'),(start,'2'),(start+timedelta(days=1),'-1')]:
            with patch('django.utils.timezone.now',return_value=moment):stock.move_stock(self.tenant,self.admin,item,self.store,'',Decimal(quantity),'report_fixture',uuid.uuid4().hex,'Historical boundary fixture')
        row=self.report_data(item=item.pk,start=str(day),end=str(day))['results'][0]
        self.assertEqual(row['opening'],'7.000');self.assertEqual(row['incoming'],'2.000');self.assertEqual(row['closing'],'9.000')
        self.assertEqual(row['quantity'],'8.000');self.assertEqual(row['quantity_difference'],'0.000')
        self.assertEqual(self.report_data('ledger',item=item.pk,start=str(day),end=str(day))['count'],1)
    def test_wip_is_issued_less_returns_consumption_and_scrap_not_double_stock_deduction(self):
        row=self.report_data('wip')['results'][0]
        self.assertEqual(row['issue'],'8.000');self.assertEqual(row['consume'],'8.000');self.assertEqual(row['wip_quantity'],'0.000')
        self.assertEqual(row['unit'],'KG')
        self.assertEqual(self.api.get(self.root+'wip/',{'location':self.store.pk}).status_code,400)
    def test_shipping_reconciliation_matches_real_partial_receipt_and_inspected_return(self):
        f=self.shipping();shipment=f.deliver(f.dispatched(),'1',refused='1')
        row=self.report_data('shipping')['results'][0]
        self.assertEqual(row['dispatched_quantity'],'2.000');self.assertEqual(row['accepted'],'1.000');self.assertEqual(row['refused'],'1.000');self.assertEqual(row['unresolved_returns'],'1.000')
        f.receive_return(shipment,shipment['changed_delivery']['lines'][0]['id'])
        row=self.report_data('shipping')['results'][0];self.assertEqual(row['returned_good'],'1.000');self.assertEqual(row['unresolved_returns'],'0.000');self.assertEqual(row['in_transit'],'0.000')
    def test_filters_validate_ids_dates_unknown_values_and_pagination(self):
        foreign=Item.objects.create(manufacturer=self.other_tenant,code='OTHER',name='Other private item',unit='KG',item_type='raw',supply_route='buy')
        self.assertEqual(self.api.get(self.root+'stock/',{'item':foreign.pk}).status_code,404)
        for params in [{'end':'0001-01-01'},{'end':'9999-12-31'},{'start':'2026-12-01','end':'2026-01-01'},{'item':'invalid'},{'unknown':'bad'},{'page_size':9}]:
            self.assertEqual(self.api.get(self.root+'stock/',params).status_code,400)
        for n in range(11):
            item=Item.objects.create(manufacturer=self.tenant,code=f'ROW{n:02}',name='Pagination fixture',unit='KG',item_type='raw',supply_route='buy')
            stock.move_stock(self.tenant,self.admin,item,self.store,'',Decimal('1'),'report_fixture',uuid.uuid4().hex,'Pagination fixture')
        data=self.report_data(search='ROW');self.assertEqual(data['count'],11);self.assertEqual(len(data['results']),10)
        self.assertEqual(len(self.report_data(search='ROW',page=2)['results']),1)
    def test_employee_reads_but_bulk_exports_and_history_require_manufacturer_admin(self):
        self.api.force_authenticate(self.employee);self.report_data()
        self.assertEqual(self.api.post(self.root+'stock/export/',{},format='json').status_code,403)
        self.assertEqual(self.api.get(self.root+'exports/').status_code,403)
        platform=get_user_model().objects.create_superuser(username='report-platform',password='Synthetic-Only-741!')
        self.api.force_authenticate(platform);self.assertEqual(self.api.get(self.root+'stock/').status_code,404)
        self.api.force_authenticate(None);self.assertEqual(self.api.get(self.root+'stock/').status_code,401)
    def test_csv_export_is_audited_hashed_and_neutralizes_spreadsheet_formulas(self):
        item=Item.objects.create(manufacturer=self.tenant,code='CSV',name=' =SUM(1,1)',unit='KG',item_type='raw',supply_route='buy')
        stock.move_stock(self.tenant,self.admin,item,self.store,'',Decimal('2'),'report_fixture',uuid.uuid4().hex,'CSV security fixture')
        response=self.api.post(self.root+'stock/export/',{'item':item.pk},format='json');self.assertEqual(response.status_code,200)
        self.assertIn('private',response['Cache-Control']);self.assertEqual(response['X-Content-Type-Options'],'nosniff')
        rows=list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))));self.assertEqual(rows[1][1],"' =SUM(1,1)")
        self.assertEqual(rows[1][2],'KG');audit=ExportEvent.objects.get();self.assertEqual(audit.row_count,1);self.assertEqual(audit.sha256,hashlib.sha256(response.content).hexdigest())
        self.assertEqual(self.api.get(self.root+'exports/').data['count'],1)
        if connection.vendor=='postgresql':
            with self.assertRaises(DatabaseError),transaction.atomic():ExportEvent.objects.filter(pk=audit.pk).update(row_count=2)
    def test_oversized_export_fails_without_partial_file_or_audit(self):
        # Exercise the boundary without generating ten thousand warehouse facts.
        with patch('ManufacturingReports.views.ReportAPI.selected',return_value=(None,{},[object()]*10001,None,None,None)):
            result=self.api.post(self.root+'stock/export/',{},format='json')
        self.assertEqual(result.status_code,400);self.assertEqual(ExportEvent.objects.count(),0)
    @skipUnless(connection.vendor=='postgresql','PostgreSQL RLS required')
    def test_runtime_report_queries_exports_and_append_only_history_obey_tenant_context(self):
        role='reports_test_'+uuid.uuid4().hex[:12]
        with connection.cursor() as c:
            c.execute(f'CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS');c.execute(f'GRANT USAGE ON SCHEMA public TO {role}')
            c.execute(f'GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO {role}');c.execute(f'GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}');c.execute(f'SET LOCAL ROLE {role}')
        try:
            self.assertGreater(self.report_data()['count'],0)
            result=self.api.post(self.root+'stock/export/',{},format='json');self.assertEqual(result.status_code,200)
            with tenant_scope(self.admin.pk,self.tenant.pk):
                self.assertEqual(ExportEvent.objects.count(),1)
                self.assertEqual(ExportEvent.objects.update(row_count=999),0)
                self.assertEqual(ExportEvent.objects.all().delete()[0],0)
            with tenant_scope(self.other.pk,self.other_tenant.pk):self.assertEqual(ExportEvent.objects.count(),0);self.assertEqual(Balance.objects.count(),0)
            set_context();self.assertEqual(ExportEvent.objects.count(),0);self.assertEqual(Movement.objects.count(),0)
        finally:
            with connection.cursor() as c:c.execute('RESET ROLE')
