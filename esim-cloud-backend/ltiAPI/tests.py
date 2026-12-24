from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import override_settings
from pylti.common import LTIException
from rest_framework.test import APITestCase

from saveAPI.models import ArduinoModelSimulationData, StateSave
from simulationAPI.models import Task, simulation
from .models import ArduinLTIConsumer, ltiSession, lticonsumer, Submission


class ConsumerTests(APITestCase):
    model = lticonsumer
    build = '/api/lti/build/'
    update = '/api/lti/update/'
    exist = '/api/lti/exist/{}/'
    delete = '/api/lti/delete/{}/'
    submissions = '/api/lti/submissions/{}/v1/master'

    def circuit(self, owner):
        return StateSave.objects.create(
            name='Circuit', owner=owner, data_dump='<xml/>', branch='master',
            version='v1', is_arduino=self.model is ArduinLTIConsumer)

    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user('owner', email='owner@example.com')
        self.other = users.create_user('other', email='other@example.com')
        self.solution = self.circuit(self.owner)
        self.initial = self.circuit(self.owner)
        self.payload = {
            'consumer_key': 'course', 'secret_key': 'assignment-secret',
            'model_schematic': self.solution.pk,
            'initial_schematic': self.initial.pk, 'scored': True, 'score': 1,
        }
        if self.model is lticonsumer:
            self.payload['sim_params'] = ['voltage']
        else:
            self.payload.update(view_code=False, con_weightage=60)
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.build, self.payload, format='json')
        self.assertEqual(response.status_code, 201)
        self.payload['id'] = response.json()['id']
        self.consumer = self.model.objects.get(pk=self.payload['id'])

    def test_owner_can_read_update_and_delete(self):
        for circuit in (self.solution, self.initial):
            response = self.client.get(self.exist.format(circuit.save_id))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data['secret_key'], 'assignment-secret')
        response = self.client.post(
            self.update, dict(self.payload, secret_key='changed'),
            format='json')
        self.assertEqual(response.status_code, 200)
        self.consumer.refresh_from_db()
        self.assertEqual(self.consumer.secret_key, 'changed')
        url = self.submissions.format(self.solution.save_id)
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.delete(self.delete.format(self.solution.pk))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(self.model.objects.exists())

    def test_other_user_and_anonymous_cannot_manage_assignment(self):
        own_copy = self.circuit(self.other)
        changes = dict(self.payload, model_schematic=own_copy.pk,
                       initial_schematic=own_copy.pk, owner=self.owner.pk,
                       secret_key='changed')
        for user, denied in ((self.other, 404), (None, 401)):
            self.client.force_authenticate(user)
            for url in (self.exist.format(self.solution.save_id),
                        self.exist.format(self.initial.save_id),
                        self.submissions.format(self.solution.save_id)):
                response = self.client.get(url)
                self.assertEqual(response.status_code, denied)
                self.assertNotIn(b'assignment-secret', response.content)
            response = self.client.post(self.update, changes, format='json')
            self.assertEqual(response.status_code, denied)
            response = self.client.delete(self.delete.format(self.solution.pk))
            self.assertEqual(response.status_code, denied)
            self.consumer.refresh_from_db()
            self.assertEqual(self.consumer.secret_key, 'assignment-secret')
            self.assertEqual(self.consumer.model_schematic, self.solution)
        own_copy.refresh_from_db()
        self.assertFalse(own_copy.shared)

    def test_cannot_attach_another_users_test_case(self):
        foreign = self.circuit(self.other)
        if self.model is lticonsumer:
            case = simulation.objects.create(
                owner=self.other, schematic=foreign,
                task=Task.objects.create())
        else:
            case = ArduinoModelSimulationData.objects.create(save_id=foreign)
        data = dict(self.payload, test_case=case.pk)
        for url in (self.build, self.update):
            response = self.client.post(url, data, format='json')
            self.assertEqual(response.status_code, 403)
        self.consumer.refresh_from_db()
        self.assertIsNone(self.consumer.test_case)

    def test_create_and_update_require_both_owned_circuits(self):
        foreign = self.circuit(self.other)
        for field in ('initial_schematic', 'model_schematic'):
            data = dict(self.payload, owner=self.owner.pk)
            data[field] = foreign.pk
            for url in (self.build, self.update):
                response = self.client.post(url, data, format='json')
                self.assertEqual(response.status_code, 403)
        self.client.force_authenticate(None)
        response = self.client.post(self.build, self.payload, format='json')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.model.objects.count(), 1)
        self.consumer.refresh_from_db()
        self.assertEqual(self.consumer.initial_schematic, self.initial)
        self.assertEqual(self.consumer.model_schematic, self.solution)
        foreign.refresh_from_db()
        self.assertFalse(foreign.shared)


class ArduinoConsumerTests(ConsumerTests):
    model = ArduinLTIConsumer
    build = '/api/lti/build/arduino'
    update = '/api/lti/update_arduino/'
    exist = '/api/lti/exist/arduino/{}/'
    delete = '/api/lti/arduino/delete/{}/'
    submissions = '/api/lti/arduino/submissions/{}/v1/master'


class StudentFlowTests(APITestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(
            'owner', email='owner@example.com')
        self.initial = StateSave.objects.create(
            name='Assignment', owner=self.owner, shared=True,
            data_dump='<xml/>', version='v1', branch='master')
        self.consumer = lticonsumer.objects.create(
            consumer_key='course', secret_key='assignment-secret',
            model_schematic=self.initial, initial_schematic=self.initial,
            scored=True, sim_params=['voltage'], test_case=self.simulation())
        self.launch = '/api/lti/auth/{}/'.format(self.initial.save_id)
        self.params = {
            'user_id': 'student', 'lis_result_sourcedid': 'result',
            'lis_outcome_service_url': 'https://lms.example.com/outcomes',
            'oauth_nonce': 'launch-nonce', 'oauth_timestamp': '123',
            'oauth_consumer_key': 'course', 'oauth_version': '1.0',
            'oauth_signature_method': 'HMAC-SHA1', 'oauth_signature': 'signed',
        }

    def simulation(self):
        return simulation.objects.create(
            task=Task.objects.create(), schematic=self.initial,
            result={'graph': 'false', 'data': [['voltage', '=', 1]]})

    @patch('ltiAPI.views.verify_request_common',
           side_effect=LTIException('bad'))
    def test_rejected_launch_does_not_create_session(self, verify):
        response = self.client.post(self.launch, self.params)
        self.assertEqual(response.url, '/api/lti/denied/')
        verify.assert_called_once()
        self.assertFalse(ltiSession.objects.exists())

    @override_settings(CELERY_TASK_ALWAYS_EAGER=True)
    @patch('ltiAPI.tasks.post_message', return_value=True)
    @patch('ltiAPI.views.verify_request_common', return_value=True)
    def test_anonymous_launch_and_grade(self, verify, post):
        response = self.client.post(self.launch, self.params)
        credentials = {'course': {'secret': 'assignment-secret'}}
        self.assertEqual(verify.call_args[0][0], credentials)
        self.assertNotIn('assignment-secret', response.url)
        query = parse_qs(urlsplit(response.url).fragment.split('?')[1])
        session = ltiSession.objects.get(pk=query['lti_id'][0])
        student_run = self.simulation()
        copy = StateSave.objects.create(
            data_dump='<xml/>', version='v1', branch='master')
        data = {
            'ltisession': {'id': session.id,
                           'user_id': query['lti_user_id'][0],
                           'oauth_nonce': query['lti_nonce'][0]},
            'schematic': str(copy.save_id),
            'student_simulation': student_run.pk,
        }
        submit = '/api/lti/submit/'
        response = self.client.post(submit, data, format='json')
        self.assertEqual(response.status_code, 404)
        session.simulations.add(student_run)
        invalid = dict(
            data, ltisession=dict(data['ltisession'], oauth_nonce='bad'))
        self.assertEqual(self.client.post(
            submit, invalid, format='json').status_code, 404)
        foreign = dict(data, schematic=str(self.initial.save_id))
        self.assertEqual(self.client.post(
            submit, foreign, format='json').status_code, 404)
        post.assert_not_called()
        self.assertFalse(Submission.objects.exists())
        response = self.client.post(submit, data, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'assignment-secret', response.content)
        self.assertEqual(post.call_args[0][:2], (credentials, 'course'))
        self.assertTrue(Submission.objects.get().lms_success)
        self.client.force_authenticate(self.owner)
        url = '/api/lti/submissions/{}/v1/master'.format(self.initial.save_id)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('secret_key', response.data[0]['project'])
        self.assertEqual(response.data[0]['ltisession']['user_id'], 'student')

    def test_config_does_not_share_private_schematic(self):
        self.initial.shared = False
        self.initial.save()
        response = self.client.get(
            '/api/lti/{}/config.xml/'.format(self.initial.save_id))
        self.assertNotIn(b'assignment-secret', response.content)
        self.initial.refresh_from_db()
        self.assertFalse(self.initial.shared)
