from django.test import TestCase
from rest_framework.test import APIClient


class SchemaTests(TestCase):
    def test_schema_documents_actions_errors_and_is_public(self):
        response = APIClient().get('/api/schema/', HTTP_ACCEPT='application/vnd.oai.openapi+json')
        self.assertEqual(response.status_code, 200)
        schema = response.json()
        for path in ['/api/overview/', '/api/reminders/', '/api/clinics/{id}/slots/',
                     '/api/appointments/{id}/reschedule/', '/api/transport/{id}/advance/']:
            self.assertIn(path, schema['paths'])
        error = schema['components']['schemas']['Error']
        self.assertEqual(set(error['properties']), {'code', 'detail', 'fields'})

    def test_swagger_is_not_public_with_debug_disabled(self):
        self.assertEqual(APIClient().get('/api/docs/').status_code, 404)
