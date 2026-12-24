from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.test import APITestCase

from saveAPI.models import StateSave
from simulationAPI.models import Task, simulation
from .models import Submission, lticonsumer, ltiSession


class SubmissionTests(APITestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user('owner', email='owner@example.com')
        self.other = users.create_user('other', email='other@example.com')
        circuit = StateSave.objects.create(
            owner=self.owner, data_dump='<x/>', version='1', branch='master')
        self.reference = self.run_with({'graph': 'false',
                                        'data': [['out', '=', '5.0']]})
        self.consumer = lticonsumer.objects.create(
            consumer_key='k', secret_key='s', model_schematic=circuit,
            initial_schematic=circuit, scored=True, sim_params=['out'],
            test_case=self.reference)
        self.session = ltiSession.objects.create(
            lti_consumer=self.consumer, user_id='u', oauth_nonce='n',
            oauth_consumer_key='k')
        for task in ('send_grade_passback', 'send_arduino_grade_passback'):
            patcher = patch('ltiAPI.views.' + task)
            setattr(self, task, patcher.start())
            self.addCleanup(patcher.stop)

    @staticmethod
    def run_with(result):
        return simulation.objects.create(
            task=Task.objects.create(), netlist='x', result=result)

    def submit(self, result):
        run = self.run_with(result)
        self.session.simulations.add(run)
        copy = StateSave.objects.create(
            data_dump='<x/>', version='1', branch='master')
        return self.client.post('/api/lti/submit/', {
            'ltisession': {'id': self.session.id, 'user_id': 'u',
                           'oauth_nonce': 'n'},
            'schematic': str(copy.save_id), 'student_simulation': run.id,
        }, format='json')

    def test_close_answer_gets_full_marks(self):
        response = self.submit({'graph': 'false',
                                'data': [['out', '=', '5.001']]})
        self.assertEqual((response.status_code, response.data['score']),
                         (200, 1))

    def test_failed_run_scores_zero(self):
        response = self.submit({'fail': 'x', 'error_help': None})
        self.assertEqual((response.status_code, response.data['score']),
                         (200, 0))

    def test_unfinished_run_is_not_graded(self):
        response = self.submit(None)
        self.assertEqual(response.status_code, 409)
        self.assertFalse(Submission.objects.exists())

    def test_broken_reference_is_not_graded(self):
        self.reference.result = {'fail': 'x'}
        self.reference.save()
        response = self.submit({'graph': 'false', 'data': []})
        self.assertEqual(response.status_code, 409)
        self.assertFalse(Submission.objects.exists())

    def test_only_the_teacher_can_resend_or_see_analytics(self):
        self.submit({'graph': 'false', 'data': [['out', '=', '5.0']]})
        self.send_grade_passback.reset_mock()
        resend = '/api/lti/resend/%d/' % Submission.objects.get().id
        analytics = '/api/lti/analytics/%s/' % self.consumer.id
        for user, code in ((None, 401), (self.other, 404)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.post(resend).status_code, code)
            self.assertEqual(self.client.get(analytics).status_code, code)
        self.send_grade_passback.delay.assert_not_called()
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(resend).status_code, 200)
        self.send_grade_passback.delay.assert_called_once()
        self.assertEqual(self.client.get(analytics).data['average_score'], 1)
