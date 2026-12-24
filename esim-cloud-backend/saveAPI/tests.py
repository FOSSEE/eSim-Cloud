from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from django.contrib.auth.models import Group
from django.core.files.storage import FileSystemStorage
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework import status

from publishAPI.models import Project
from saveAPI.models import Gallery, StateSave
from saveAPI.serializers import StateSaveSerializer
from workflowAPI.models import CustomGroup, State

User = get_user_model()


class PinnedFieldOrderingTest(TestCase):
    """
    Tests that UserSavesView returns pinned=True saves before
    pinned=False saves, regardless of save_time ordering.
    """

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='testuser_pinned',
            password='testpassword123',
            email='testuser_pinned@example.com',
        )
        self.client.force_authenticate(user=self.user)

        # Create an UNPINNED save first (older in DB order)
        self.unpinned_save = StateSave.objects.create(
            name='Unpinned Circuit',
            description='This circuit is not pinned',
            data_dump='<xml>unpinned</xml>',
            owner=self.user,
            version='v1',
            branch='master',
            is_arduino=False,
            pinned=False,
        )

        # Create a PINNED save second (newer in DB order)
        self.pinned_save = StateSave.objects.create(
            name='Pinned Circuit',
            description='This circuit is pinned to the top',
            data_dump='<xml>pinned</xml>',
            owner=self.user,
            version='v1',
            branch='master',
            is_arduino=False,
            pinned=True,
        )

    def test_pinned_saves_appear_first_in_list(self):
        """
        GET /save/list must return the pinned save before the unpinned
        save, even when both belong to the same user.
        """
        url = reverse('listSaves')
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        data = response.json()
        self.assertGreaterEqual(
            len(data), 2,
            'Expected at least 2 saves in response'
        )

        # Collect save_ids in the order returned by the API
        returned_ids = [str(item['save_id']) for item in data]

        pinned_index = returned_ids.index(str(self.pinned_save.save_id))
        unpinned_index = returned_ids.index(str(self.unpinned_save.save_id))

        self.assertLess(
            pinned_index,
            unpinned_index,
            'Pinned save must appear before unpinned save in /save/list response. '
            f'Got pinned at index {pinned_index}, unpinned at index {unpinned_index}.'
        )

    def test_pinned_field_present_in_response(self):
        """
        Each item in the /save/list response must include the pinned field.
        """
        url = reverse('listSaves')
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()

        for item in data:
            self.assertIn(
                'pinned', item,
                f"'pinned' field missing from save {item.get('save_id')}"
            )

    def test_pinned_field_values_are_correct(self):
        """
        The pinned field value in the response must match what was set
        on the model instance.
        """
        url = reverse('listSaves')
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json()

        by_save_id = {item['save_id']: item for item in data}

        self.assertTrue(
            by_save_id[str(self.pinned_save.save_id)]['pinned'],
            'pinned_save should have pinned=True in the response'
        )
        self.assertFalse(
            by_save_id[str(self.unpinned_save.save_id)]['pinned'],
            'unpinned_save should have pinned=False in the response'
        )


class CircuitWriteTests(TestCase):
    image = ('data:image/png;base64,'
             'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAw'
             'CAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')

    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        for model, field in ((StateSave, 'base64_image'), (Gallery, 'media')):
            storage = patch.object(model._meta.get_field(field), 'storage',
                                   FileSystemStorage(media.name))
            storage.start()
            self.addCleanup(storage.stop)
        self.client = APIClient()
        self.owner = User.objects.create_user(
            username='owner', email='owner@example.com')
        self.other = User.objects.create_user(
            username='other', email='other@example.com')
        self.circuit = StateSave.objects.create(
            owner=self.owner, name='Original', data_dump='old', shared=True,
            version='v1', branch='master')
        self.uid = str(self.circuit.save_id)
        self.body = dict(save_id=self.uid, version='v1', branch='master',
                         data_dump='new', name='Edited', description='Updated',
                         base64_image=self.image, esim_libraries='[]',
                         owner=self.other.pk)

    def request_as(self, user, method, url, data):
        self.client.force_authenticate(user=user)
        if url == reverse('saveState'):
            return self.client.post(
                url, urlencode(data),
                content_type='application/x-www-form-urlencoded')
        return getattr(self.client, method)(url, data, format='json')

    def assert_denied(self, method, url, data=None, users=None):
        def snapshot():
            return (list(StateSave.objects.order_by('pk').values()),
                    list(Gallery.objects.order_by('pk').values()))

        before = snapshot()
        for user in users or (self.other, None):
            with self.subTest(user=user, method=method, url=url):
                response = self.request_as(user, method, url, data)
                self.assertIn(response.status_code, (401, 403, 404))
                self.assertEqual(snapshot(), before)

    def owner_write(self, method, url, data=None):
        self.assert_denied(method, url, data)
        response = self.request_as(self.owner, method, url, data)
        self.assertIn(response.status_code, (200, 204), response.content)
        return response

    def test_overwrite(self):
        self.owner_write('post', reverse('saveState'), self.body)
        self.circuit.refresh_from_db()
        self.assertEqual(self.circuit.data_dump, 'new')
        self.assertTrue(self.circuit.base64_image)
        self.assertEqual(self.circuit.owner, self.owner)

    def test_json_save_ignores_forged_owner(self):
        url = reverse('saveState')
        for user in (self.other, None, self.owner):
            self.client.force_authenticate(user=user)
            response = self.client.post(url, self.body, format='json')
            self.circuit.refresh_from_db()
            self.assertEqual(self.circuit.owner, self.owner)
            if user == self.owner:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.circuit.data_dump, 'new')
            else:
                self.assertIn(response.status_code, (401, 403, 404))
                self.assertEqual(self.circuit.data_dump, 'old')

    def test_duplicate_content_rename(self):
        body = dict(self.body, version='v2', data_dump='old')
        response = self.owner_write('post', reverse('saveState'), body)
        self.assertTrue(response.data['duplicate'])
        self.assertEqual(StateSave.objects.count(), 1)
        self.circuit.refresh_from_db()
        self.assertEqual(self.circuit.name, 'Edited')
        self.assertEqual(self.circuit.description, 'Updated')

    def test_new_version_and_branch(self):
        for version, branch in [('v2', 'master'), ('v1', 'feature')]:
            body = dict(self.body, version=version, branch=branch)
            self.owner_write('post', reverse('saveState'), body)
            saved = StateSave.objects.get(save_id=self.uid, version=version,
                                          branch=branch)
            self.assertEqual(saved.owner, self.owner)

    def test_unknown_ownerless_and_mixed_ids_are_not_claimable(self):
        url = reverse('saveState')
        self.assert_denied('post', url, dict(self.body, save_id=str(uuid4())))
        self.circuit.owner = None
        self.circuit.save()
        self.assert_denied('post', url, self.body)
        StateSave.objects.create(owner=self.other, save_id=self.uid,
                                 branch='feature', version='v1', data_dump='x')
        self.assert_denied('post', url, dict(self.body, version='v2'))

    def test_fresh_save_ignores_owner_and_allows_lti_submission(self):
        body = self.body.copy()
        del body['save_id']
        for user in (self.owner, None):
            response = self.request_as(
                user, 'post', reverse('saveState'), body)
            self.assertEqual(response.status_code, 200)
            saved = StateSave.objects.get(save_id=response.data['save_id'])
            self.assertNotEqual(saved.save_id, self.circuit.save_id)
            self.assertEqual(saved.owner, user)
            self.assertFalse(saved.shared)
        self.assertTrue(StateSaveSerializer().fields['owner'].read_only)

    def test_project_requires_its_author_even_for_new_circuits(self):
        project = Project.objects.create(
            author=self.owner, title='Project',
            state=State.objects.create(name='Draft'))
        body = dict(self.body, project_id=str(project.pk))
        del body['save_id']
        response = self.owner_write('post', reverse('saveState'), body)
        saved = StateSave.objects.get(save_id=response.data['save_id'])
        self.assertEqual(saved.project, project)
        self.assertTrue(saved.shared)
        project.author = self.other
        project.save()
        body.update(save_id=self.uid, version='v2')
        self.assert_denied('post', reverse('saveState'), body, [self.owner])

    def test_detail_update_cannot_transfer_or_reparent(self):
        url = reverse('fetchState', args=[self.uid, 'v1', 'master'])
        self.owner_write('post', url, dict(
            name='Changed', pinned=True, owner=self.other.pk, branch='other',
            save_id=str(uuid4()), project_id=str(uuid4())))
        self.circuit.refresh_from_db()
        self.assertTrue(self.circuit.pinned)
        self.assertEqual(self.circuit.name, 'Changed')
        self.assertEqual(self.circuit.owner, self.owner)
        self.assertEqual(str(self.circuit.save_id), self.uid)
        self.assertEqual(self.circuit.branch, 'master')
        self.assertIsNone(self.circuit.project)

    def test_share_toggles(self):
        url = reverse('shareState', args=[self.uid, 'off', 'v1', 'master'])
        self.owner_write('post', url)
        self.circuit.refresh_from_db()
        self.assertFalse(self.circuit.shared)
        url = reverse('setCircuitShared', args=[self.uid, 'v1', 'master'])
        self.owner_write('patch', url, {'shared': True})
        self.circuit.refresh_from_db()
        self.assertTrue(self.circuit.shared)

    def test_delete_routes(self):
        for name, args in [('fetchState', [self.uid, 'v1', 'master']),
                           ('getSpecificVersion', ['v1', self.uid, 'master']),
                           ('deleteBranch', [self.uid, 'master']),
                           ('deleteCircuit', [self.uid])]:
            with self.subTest(route=name):
                self.owner_write('delete', reverse(name, args=args))
                self.assertFalse(StateSave.objects.exists())
                self.circuit.pk = None
                self.circuit.save()

    def test_public_read_and_authenticated_fork(self):
        for name in ('fetchState', 'sharedCircuit'):
            url = reverse(name, args=[self.uid, 'v1', 'master'])
            self.assertEqual(self.client.get(url).status_code, 200)
        url = reverse('copyState', args=['v1', self.uid, 'master'])
        self.assert_denied('post', url, users=[None])
        response = self.request_as(self.other, 'post', url, self.body)
        self.assertEqual(response.status_code, 200)
        fork = StateSave.objects.get(save_id=response.data['save_id'])
        self.assertNotEqual(fork.save_id, self.circuit.save_id)
        self.assertEqual(fork.owner, self.other)
        self.assertFalse(fork.shared)
        self.assertEqual(fork.data_dump, self.circuit.data_dump)
        self.circuit.refresh_from_db()
        self.assertEqual(self.circuit.owner, self.owner)

    def test_private_copy_requires_owner(self):
        self.circuit.shared = False
        self.circuit.save()
        url = reverse('copyState', args=['v1', self.uid, 'master'])
        self.owner_write('post', url)
        self.assertEqual(StateSave.objects.filter(owner=self.owner).count(), 2)

    def test_gallery_requires_staff_role(self):
        staff = Group.objects.create(name='Gallery editors')
        CustomGroup.objects.create(group=staff, is_type_staff=True)
        self.owner.groups.add(staff)
        self.other.groups.add(Group.objects.create(name='Ordinary group'))
        url = reverse('fetchGallerySchematic', args=['gallery1'])
        self.owner_write('post', url, dict(save_id='gallery1', data_dump='xml',
                                           media=self.image, name='Demo'))
        self.assertTrue(Gallery.objects.filter(save_id='gallery1').exists())
        self.owner_write('delete', url)
        self.assertFalse(Gallery.objects.exists())
