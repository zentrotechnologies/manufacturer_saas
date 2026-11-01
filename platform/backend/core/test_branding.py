from core.testing import licensed_manufacturer
import io
import json
import tempfile
from PIL import Image
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client, override_settings
from rest_framework.test import APIClient
from .models import Manufacturer, Membership


class ManufacturerBrandingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_user(username='brand-admin', password='Testing-Pass-294!')
        cls.employee = User.objects.create_user(username='brand-employee')
        cls.platform = User.objects.create_superuser(username='brand-platform')
        cls.barge = licensed_manufacturer(name='Barge Cranes', slug='barge-brand', industry='Cranes')
        cls.aircare = licensed_manufacturer(name='Aircare', slug='aircare-brand', industry='Cooling')
        Membership.objects.create(user=cls.admin, manufacturer=cls.barge, role='admin')
        Membership.objects.create(user=cls.employee, manufacturer=cls.barge, role='employee')

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.override = override_settings(MEDIA_ROOT=self.directory.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def image(self, size=(100, 70)):
        buffer = io.BytesIO()
        Image.new('RGB', size, '#204674').save(buffer, 'PNG')
        return SimpleUploadedFile('logo.png', buffer.getvalue(), content_type='image/png')

    def test_profile_and_logo_saved_together(self):
        result = self.api.patch('/api/workspace/barge-brand/profile/', {
            'legal_name': 'Barge Example Limited', 'primary_color': '#164b75', 'logo': self.image()}, format='multipart')
        self.assertEqual(result.status_code, 200)
        self.barge.refresh_from_db()
        self.assertEqual(self.barge.primary_color, '#164b75')
        self.assertTrue(self.barge.logo.name.endswith('.png'))
        response = Client().get('/branding/barge-brand/logo/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertTrue(b''.join(response.streaming_content).startswith(b'\x89PNG'))

    def test_invalid_upload_does_not_change_profile(self):
        response = self.api.patch('/api/workspace/barge-brand/profile/', {
            'name': 'Must not save', 'logo': SimpleUploadedFile('fake.png', b'not-an-image', content_type='image/png')}, format='multipart')
        self.assertEqual(response.status_code, 400)
        self.barge.refresh_from_db()
        self.assertEqual(self.barge.name, 'Barge Cranes')

    def test_logo_size_dimensions_and_svg_rejected(self):
        for upload in [self.image((10, 10)), self.image((4097, 32)),
                       SimpleUploadedFile('logo.svg', b'<svg/>', content_type='image/svg+xml'),
                       SimpleUploadedFile('large.png', b'x' * (2 * 1024 * 1024 + 1), content_type='image/png')]:
            response = self.api.post('/api/workspace/barge-brand/logo/', {'logo': upload}, format='multipart')
            self.assertEqual(response.status_code, 400)

    def test_branding_edits_require_own_admin_membership(self):
        self.assertEqual(self.api.patch('/api/workspace/aircare-brand/profile/', {'name': 'Wrong tenant'}, format='json').status_code, 404)
        self.api.force_authenticate(self.employee)
        self.assertEqual(self.api.patch('/api/workspace/barge-brand/profile/', {'name': 'Wrong role'}, format='json').status_code, 403)
        self.assertEqual(self.api.post('/api/workspace/barge-brand/logo/', {'logo': self.image()}, format='multipart').status_code, 403)

    def test_public_brand_contains_no_private_company_contact_fields(self):
        data = Client().get('/branding/barge-brand/').json()['data']
        self.assertEqual(data['name'], 'Barge Cranes')
        self.assertNotIn('contact_email', data)
        self.assertNotIn('address', data)

    def test_employee_context_receives_own_company_branding(self):
        self.api.force_authenticate(self.employee)
        data = self.api.get('/api/workspace/context/').data
        self.assertEqual(len(data['memberships']), 1)
        self.assertEqual(data['memberships'][0]['manufacturer']['name'], 'Barge Cranes')
        self.assertIn('logo_url', data['memberships'][0]['manufacturer'])

    def test_contrast_gstin_and_unauthorized_fields_are_validated(self):
        for values in [{'primary_color': '#ffffff'}, {'primary_color': 'red'}, {'gstin': 'invalid'}, {'active': False}, {'slug': 'renamed'}]:
            self.assertEqual(self.api.patch('/api/workspace/barge-brand/profile/', values, format='json').status_code, 400)

    def test_branded_login_checks_membership(self):
        client = Client()
        credentials = {'username': 'brand-admin', 'password': 'Testing-Pass-294!', 'manufacturer': 'aircare-brand'}
        self.assertEqual(client.post('/api/User/login', credentials, content_type='application/json').status_code, 400)
        credentials['manufacturer'] = 'barge-brand'
        response = client.post('/api/User/login', credentials, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['redirect'], '/?manufacturer=barge-brand')

    def test_platform_can_create_manufacturer_with_logo(self):
        self.api.force_authenticate(self.platform)
        response = self.api.post('/api/workspace/manufacturers/', {
            'name': 'New Factory', 'slug': 'new-factory-brand', 'industry': 'Engineering',
            'logo': self.image(), 'primary_color': '#164b75',
            'admin': json.dumps({'username': 'new-brand-admin', 'email': 'admin@brand.example', 'password': 'Testing-Pass-294!'})}, format='multipart')
        self.assertEqual(response.status_code, 201)
        self.assertTrue(Manufacturer.objects.get(slug='new-factory-brand').logo)

    def test_remove_logo_and_disable_public_brand(self):
        self.api.post('/api/workspace/barge-brand/logo/', {'logo': self.image()}, format='multipart')
        self.assertEqual(self.api.delete('/api/workspace/barge-brand/logo/').status_code, 200)
        self.assertEqual(Client().get('/branding/barge-brand/logo/').status_code, 404)
        self.barge.active = False
        self.barge.save()
        self.assertEqual(Client().get('/branding/barge-brand/').status_code, 404)
