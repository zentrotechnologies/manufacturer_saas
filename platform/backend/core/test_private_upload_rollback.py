"""Exercise real module upload endpoints, including failures after file/row writes."""
import hashlib,io,tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction,connection
from django.test import TestCase,override_settings
from rest_framework.exceptions import ValidationError
from Commercial import tests as commercial
from ManufacturingEngineering import tests as engineering
from ManufacturingSupply import tests as supply
from ManufacturingProduction import tests as production
from ManufacturingFulfilment import tests as packing
from ManufacturingFulfilment import test_shipping as shipping


class ManufacturingUploadRollbackTests(TestCase):
    def image(self):
        buffer=io.BytesIO();Image.new('RGB',(8,8),'green').save(buffer,format='PNG')
        return SimpleUploadedFile('retained.png',buffer.getvalue(),content_type='image/png')

    def test_all_manufacturing_uploads_preserve_originals_and_remove_failed_new_files(self):
        cases=[('commercial',commercial.CommercialWorkflowTests,'commercial_attachments','Commercial.views.services.event'),
            ('engineering',engineering.EngineeringTests,'engineering_documents','ManufacturingEngineering.views.services.audit'),
            ('supply',supply.SupplyTests,'supply_documents','ManufacturingSupply.views.services.audit'),
            ('production',production.ProductionTests,'production_documents','ManufacturingProduction.views.services.changed'),
            ('packing',packing.PackingTests,'fulfilment_attachments','ManufacturingFulfilment.views.services.changed'),
            ('shipping',shipping.ShippingTests,'shipment_attachments','ManufacturingFulfilment.shipping_views.services.changed')]
        for name,base,folder,audit in cases:
            with self.subTest(module=name),tempfile.TemporaryDirectory() as directory,override_settings(MEDIA_ROOT=directory),transaction.atomic():
                fixture=None
                restricted=getattr(self,'restricted_role',False)
                try:
                    isolated=type('IsolatedUploadFixture',(base,),{})
                    isolated.setUpTestData();fixture=isolated(methodName='runTest');fixture.setUp()
                    parent=fixture.adjustment() if name=='supply' else fixture.create()
                    if restricted:
                        with connection.cursor() as cursor:cursor.execute('SET LOCAL ROLE zentro_manufacturer_app')
                    root=Path(settings.MEDIA_ROOT)
                    suffix='drawings/' if name=='engineering' else 'attachments/'
                    url=fixture.base+str(parent['id'])+'/'+suffix
                    def payload(version,number):
                        values={'file':self.image()}
                        if name=='engineering':values.update(version=version,kind='drawing',drawing_number=f'GA-ROLLBACK-{number}',drawing_revision='A',title='Synthetic retained drawing')
                        if name=='shipping':values['kind']='delivery_evidence'
                        return values
                    first=fixture.api.post(url,payload(parent['version'],1),format='multipart')
                    self.assertEqual(first.status_code,201,first.data)
                    retained={path:hashlib.sha256(path.read_bytes()).hexdigest() for path in root.rglob('*') if path.is_file()}
                    self.assertEqual(len(retained),1)
                    self.assertEqual(next(iter(retained)).relative_to(root).parts[0],folder)
                    with patch(audit,side_effect=ValidationError({'detail':'Synthetic audit rejection after attachment insert'})) as rejected:
                        response=fixture.api.post(url,payload(first.data['version'],2),format='multipart')
                    self.assertTrue(rejected.called)
                    self.assertEqual(response.status_code,400,response.data)
                    current={path:hashlib.sha256(path.read_bytes()).hexdigest() for path in root.rglob('*') if path.is_file()}
                    self.assertEqual(current,retained)
                    refreshed=fixture.api.get(fixture.base+str(parent['id'])+'/')
                    self.assertEqual(refreshed.status_code,200,refreshed.data)
                    self.assertEqual(refreshed.data['version'],first.data['version'])
                    key='drawings' if name=='engineering' else 'attachments'
                    self.assertEqual(len(refreshed.data[key]),1)
                finally:
                    if restricted and not connection.needs_rollback:
                        with connection.cursor() as cursor:cursor.execute('RESET ROLE')
                    transaction.set_rollback(True)
                    if fixture is not None:fixture.doCleanups()
