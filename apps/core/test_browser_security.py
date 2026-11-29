from django.test import TestCase, override_settings
from django.core.cache import cache
from rest_framework.test import APIClient


class BrowserSecurityTests(TestCase):
    @override_settings(CORS_ALLOWED_ORIGINS=['https://owner.example'])
    def test_preflight_allows_only_configured_origin(self):
        client = APIClient()
        for origin in ['https://owner.example', 'https://other.example']:
            response = client.options('/api/auth/login/', HTTP_ORIGIN=origin,
                HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST', HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type,authorization,idempotency-key')
            if origin == 'https://owner.example':
                self.assertEqual(response['Access-Control-Allow-Origin'], origin)
                self.assertIn('idempotency-key', response['Access-Control-Allow-Headers'])
            else:
                self.assertNotIn('Access-Control-Allow-Origin', response)

    @override_settings(AUTH_LOGIN_RATE='2/min', AUTH_REGISTER_RATE='2/min',
                       CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
    def test_auth_limits_return_standard_429(self):
        cache.clear()
        client = APIClient()
        for endpoint in ['login', 'register']:
            for _ in range(2):
                self.assertEqual(client.post(f'/api/auth/{endpoint}/', {}).status_code, 400)
            response = client.post(f'/api/auth/{endpoint}/', {})
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.data['code'], 'throttled')
            self.assertIn('Retry-After', response)
