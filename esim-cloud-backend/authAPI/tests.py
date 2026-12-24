from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from authAPI.models import PendingUser

User = get_user_model()


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class SignupActivationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def _signup(self):
        return self.client.post('/api/auth/users/', {
            'username': 'alice',
            'email': 'alice@example.com',
            'password': 'Str0ng-pass!',
        }, format='json')

    def test_signup_creates_pending_user_only(self):
        r = self._signup()
        self.assertEqual(r.status_code, 201)
        self.assertTrue(
            PendingUser.objects.filter(email='alice@example.com').exists())
        self.assertFalse(User.objects.filter(username='alice').exists())

    def test_signup_response_does_not_contain_the_otp(self):
        for user in ('', 'youremail@gmail.com'):
            with self.settings(EMAIL_HOST_USER=user,
                               EMAIL_HOST_PASSWORD='yourpassword'):
                response = self._signup()
            token = PendingUser.objects.get(email='alice@example.com').token
            self.assertNotIn(token, response.content.decode())
            self.assertIn(token, mail.outbox[-1].body)

    def test_wrong_otp_is_rejected(self):
        self._signup()
        pending = PendingUser.objects.get(email='alice@example.com')
        wrong = '000000' if pending.token != '000000' else '111111'
        r = self.client.post('/api/auth/users/activation/', {
            'email': 'alice@example.com', 'token': wrong}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(username='alice').exists())

    def test_correct_otp_activates_user(self):
        self._signup()
        pending = PendingUser.objects.get(email='alice@example.com')
        r = self.client.post('/api/auth/users/activation/', {
            'email': 'alice@example.com', 'token': pending.token},
            format='json')
        self.assertEqual(r.status_code, 204)
        user = User.objects.get(username='alice')
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password('Str0ng-pass!'))
        self.assertFalse(PendingUser.objects.exists())


class LoginAndProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='bob', email='bob@example.com', password='Str0ng-pass!')
        self.client = APIClient()

    def _login(self):
        r = self.client.post('/api/auth/token/login/', {
            'username': 'bob', 'password': 'Str0ng-pass!'}, format='json')
        self.assertEqual(r.status_code, 200)
        return r.data['auth_token']

    def test_login_sets_last_login(self):
        self.assertIsNone(self.user.last_login)
        self._login()
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.last_login)

    def test_profile_requires_authentication(self):
        r = self.client.get('/api/auth/user/profile/')
        self.assertIn(r.status_code, (401, 403))

    def test_get_profile(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self._login())
        r = self.client.get('/api/auth/user/profile/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['username'], 'bob')
        self.assertEqual(r.data['email'], 'bob@example.com')
        self.assertIn('date_joined', r.data)
        self.assertIn('last_login', r.data)

    def test_patch_profile(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self._login())
        r = self.client.patch('/api/auth/user/profile/', {
            'first_name': 'Bob', 'last_name': 'Builder'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Bob')
        self.assertEqual(self.user.last_name, 'Builder')
