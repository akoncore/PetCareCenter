from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from apps.clinics.models import Clinic
from apps.pets.models import Pet
from apps.users.models import CustomUser
from .models import Appointment, Service


class AvailabilityTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create(email='slots@example.test')
        self.clinic = Clinic.objects.create(name='Slots', email='slots@clinic.test',
            opening_hours={key: [['09:00', '18:00']] for key in ['mon','tue','wed','thu','fri','sat','sun']})
        self.service = Service.objects.create(clinic=self.clinic, name='Exam', duration_minutes=60)
        self.pet = Pet.objects.create(owner=self.user, name='Luna', species='cat')
        self.day = timezone.now().date() + timedelta(days=2)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def payload(self, hour, minute=0):
        return {'clinic': self.clinic.pk, 'pet': self.pet.pk, 'service': self.service.pk,
                'starts_at': datetime.combine(self.day, time(hour, minute), ZoneInfo(self.clinic.timezone)).isoformat()}

    def test_occupied_slots_match_booking_conflicts_and_closing_boundary(self):
        self.assertEqual(self.client.post('/api/appointments/', self.payload(9)).status_code, 201)
        response = self.client.get(f'/api/clinics/{self.clinic.pk}/slots/', {'service': self.service.pk, 'date': self.day})
        self.assertEqual(response.status_code, 200, response.data)
        slots = {datetime.fromisoformat(s['starts_at']).time(): s['available'] for s in response.data['slots']}
        self.assertFalse(slots[time(9,30)])
        self.assertTrue(slots[time(10)])
        self.assertEqual(self.client.post('/api/appointments/', self.payload(9,30)).status_code, 409)
        self.assertEqual(self.client.post('/api/appointments/', self.payload(17)).status_code, 201)
        self.assertEqual(self.client.post('/api/appointments/', self.payload(17,30)).status_code, 400)

    def test_past_day_and_invalid_query(self):
        url = f'/api/clinics/{self.clinic.pk}/slots/'
        self.assertEqual(self.client.get(url, {'service': self.service.pk, 'date': 'bad'}).status_code, 400)
        response = self.client.get(url, {'service': self.service.pk, 'date': self.day - timedelta(days=3)})
        self.assertEqual(response.data['slots'], [])

    def test_hours_and_timezone_validation(self):
        from apps.clinics.serializers import ClinicSerializer
        for data in [{'timezone': 'unknown/invalid'}, {'opening_hours': {'mon': [['18:00','09:00']]}},
                     {'opening_hours': {'mon': [['09:00','12:00'],['11:00','13:00']]}}]:
            serializer = ClinicSerializer(self.clinic, data=data, partial=True)
            self.assertFalse(serializer.is_valid())
