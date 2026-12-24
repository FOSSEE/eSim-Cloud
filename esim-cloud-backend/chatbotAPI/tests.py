from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.utils import timezone
from requests import Timeout
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import GeminiQuota
from .views import _GEMINI_URL


@override_settings(GEMINI_API_KEY='test-key', GEMINI_REQUESTS_PER_MINUTE=1)
class GeminiTests(APITestCase):
    def setUp(self):
        http = patch('chatbotAPI.views.http_requests')
        self.http = http.start()
        self.addCleanup(http.stop)
        self.http.post.return_value.json.return_value = {
            'candidates': [{'content': {'parts': [{'text': 'Gemini reply'}]}}]
        }
        ollama = patch('chatbotAPI.views.try_ollama', return_value=None)
        self.ollama = ollama.start()
        self.addCleanup(ollama.stop)

    def sign_in(self, name='alice'):
        user = get_user_model().objects.create_user(name, name + '@example.org')
        token = Token.objects.create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + token.key)
        return user

    def send(self, **headers):
        return self.client.post('/api/chat/message/', {'message': 'no ground'},
                                format='json', **headers)

    def test_anonymous_blocked(self):
        response = self.send(HTTP_X_USER_ID='1')
        self.assertEqual(response.status_code, 401)
        self.assertIn('Sign in', response.data['detail'])
        self.http.post.assert_not_called()

    def test_token_allows_one_attempt_then_throttles(self):
        self.sign_in()
        response = self.send()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['reply'], 'Gemini reply')
        self.assertEqual(self.http.post.call_args[0][0], _GEMINI_URL)
        self.assertFalse(self.http.post.call_args[1]['allow_redirects'])

        response = self.client.post('/api/chat/message/', {
            'message': 'retry', 'user_id': 123, 'context': {'user_id': 456},
        }, format='json', HTTP_X_FORWARDED_FOR='192.0.2.3', HTTP_X_USER_ID='123')
        self.assertEqual(response.status_code, 429)
        self.assertIn('limit', response.data['detail'])
        self.assertGreater(int(response['Retry-After']), 0)
        self.http.post.assert_called_once()

    def test_distinct_users_have_independent_limits(self):
        for name in ('alice', 'bob'):
            self.sign_in(name)
            self.assertEqual(self.send().status_code, 200)
            self.assertEqual(self.send().status_code, 429)
        self.assertEqual(self.http.post.call_count, 2)

    def test_failed_attempt_counts_and_uses_rules(self):
        self.sign_in()
        self.http.post.side_effect = Timeout()
        self.assertIn('GND', self.send().data['reply'])
        self.assertEqual(self.send().status_code, 429)
        self.http.post.assert_called_once()

    @override_settings(GEMINI_REQUESTS_PER_MINUTE=2)
    def test_configured_limit_and_window_reset(self):
        user = self.sign_in()
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(self.send().status_code, 429)
        GeminiQuota.objects.filter(user=user).update(
            window_start=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(self.http.post.call_count, 3)

    def test_free_replies_do_not_need_auth_or_quota(self):
        self.ollama.return_value = 'local'
        self.assertEqual(self.send().data['reply'], 'local')
        self.ollama.return_value = None
        with self.settings(GEMINI_API_KEY=''):
            self.assertIn('GND', self.send().data['reply'])
        self.http.post.assert_not_called()
        self.assertFalse(GeminiQuota.objects.exists())

    def test_status_only_probes_ollama(self):
        response = self.client.get('/api/chat/status/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['gemini'])
        self.http.get.assert_called_once()
        self.assertTrue(self.http.get.call_args[0][0].endswith(':11434/api/tags'))
        self.http.post.assert_not_called()
