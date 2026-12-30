from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from simulationAPI.models import SpiceModel


User = get_user_model()


class SpiceModelAPITests(TestCase):
    """Tests for custom SPICE Model Editor backend endpoints."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='student1', email='student1@example.com', password='pass1234'
        )
        self.other_user = User.objects.create_user(
            username='student2', email='student2@example.com', password='pass1234'
        )
        self.client = APIClient(HTTP_HOST='localhost')
        self.client.force_authenticate(user=self.user)

    def _make_file(self, filename='1N4148.lib', content='.model 1N4148 D (IS=2.52E-9 N=1.752)\n'):
        return SimpleUploadedFile(filename, content.encode('utf-8'), content_type='text/plain')

    def test_upload_requires_authentication(self):
        anon = APIClient(HTTP_HOST='localhost')
        res = anon.post(
            '/api/simulation/models/upload',
            {'file': self._make_file(), 'name': '1N4148', 'model_type': 'model'},
            format='multipart',
        )
        self.assertEqual(res.status_code, 401)

    def test_upload_and_duplicate_name_conflict(self):
        res1 = self.client.post(
            '/api/simulation/models/upload',
            {'file': self._make_file(), 'name': '1N4148', 'model_type': 'model'},
            format='multipart',
        )
        self.assertEqual(res1.status_code, 201)
        self.assertEqual(res1.data['name'], '1N4148')

        res2 = self.client.post(
            '/api/simulation/models/upload',
            {'file': self._make_file(), 'name': '1N4148', 'model_type': 'model'},
            format='multipart',
        )
        self.assertEqual(res2.status_code, 409)

    def test_list_returns_only_own_models(self):
        SpiceModel.objects.create(
            owner=self.user,
            name='Mine',
            model_type='model',
            raw_content='.model Mine D (IS=1E-12)',
            sanitized_content='.model Mine D (IS=1E-12)',
        )
        SpiceModel.objects.create(
            owner=self.other_user,
            name='Theirs',
            model_type='model',
            raw_content='.model Theirs D (IS=1E-12)',
            sanitized_content='.model Theirs D (IS=1E-12)',
        )

        res = self.client.get('/api/simulation/models/')
        self.assertEqual(res.status_code, 200)
        names = [m['name'] for m in res.data]
        self.assertEqual(names, ['Mine'])

    def test_retrieve_patch_and_delete_owner_only(self):
        model_obj = SpiceModel.objects.create(
            owner=self.user,
            name='MyDiode',
            model_type='model',
            raw_content='.model MyDiode D (IS=1E-12)',
            sanitized_content='.model MyDiode D (IS=1E-12)',
        )

        # Owner can retrieve
        res_get = self.client.get(f'/api/simulation/models/{model_obj.id}')
        self.assertEqual(res_get.status_code, 200)
        self.assertIn('MyDiode', res_get.data['sanitized_content'])

        # Owner can PATCH update
        updated_file = self._make_file('MyDiode.lib', '.model MyDiode D (IS=5E-9 N=1.9)\n')
        res_patch = self.client.patch(
            f'/api/simulation/models/{model_obj.id}',
            {'file': updated_file, 'name': 'MyDiode', 'model_type': 'model'},
            format='multipart',
        )
        self.assertEqual(res_patch.status_code, 200)
        self.assertIn('IS=5E-9', res_patch.data['sanitized_content'])

        # Other user cannot retrieve, patch, or delete
        other_client = APIClient(HTTP_HOST='localhost')
        other_client.force_authenticate(user=self.other_user)
        self.assertEqual(other_client.get(f'/api/simulation/models/{model_obj.id}').status_code, 404)
        self.assertEqual(other_client.delete(f'/api/simulation/models/{model_obj.id}').status_code, 404)

        # Owner can delete
        res_del = self.client.delete(f'/api/simulation/models/{model_obj.id}')
        self.assertEqual(res_del.status_code, 200)
        self.assertFalse(SpiceModel.objects.filter(id=model_obj.id).exists())
