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

    def test_atomic_nested_transport_and_rollback(self):
        from unittest.mock import patch
        from .models import TransportRequest
        payload = self.payload(10)
        payload["transport"] = {"pickup_address": "Example pickup"}
        with patch("apps.booking.serializers.TransportRequest.objects.create", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                self.client.post('/api/appointments/', payload, format='json')
        self.assertEqual(Appointment.objects.count(), 0)
        self.assertEqual(TransportRequest.objects.count(), 0)
        response = self.client.post('/api/appointments/', payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['transport']['pickup_address'], 'Example pickup')
        self.assertEqual(response.data['pet_name'], self.pet.name)
        self.assertNotIn('owner_name', response.data)

    def test_appointment_list_query_count_for_twenty_records(self):
        Appointment.objects.bulk_create([
            Appointment(owner=self.user, clinic=self.clinic, pet=self.pet, service=self.service,
                        starts_at=timezone.now()+timedelta(days=2, hours=i)) for i in range(20)
        ])
        with self.assertNumQueries(3):
            response = self.client.get('/api/appointments/')
        self.assertEqual(len(response.data["results"]), 20)

    def test_reminders_are_owner_scoped_and_exclude_inactive_visits(self):
        from .models import TransportRequest
        response = self.client.post('/api/appointments/', self.payload(10))
        appointment = Appointment.objects.get(pk=response.data['id'])
        TransportRequest.objects.create(appointment=appointment, pickup_address='Example',
                                        status=TransportRequest.Status.CONFIRMED)
        response = self.client.get('/api/reminders/')
        self.assertEqual([r['type'] for r in response.data], ['appointment', 'pickup'])
        other = CustomUser.objects.create(email='other@reminders.test')
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get('/api/reminders/').data, [])
        self.client.force_authenticate(self.user)
        appointment.status = Appointment.Status.CANCELLED
        appointment.save()
        self.assertEqual(self.client.get('/api/reminders/').data, [])
        self.assertEqual(self.client.get('/api/reminders/', {'hours': 'bad'}).status_code, 400)

    def test_pagination_and_filters_are_validated_and_owner_scoped(self):
        self.client.post('/api/appointments/', self.payload(10))
        response = self.client.get('/api/appointments/', {'page_size': 1, 'search': 'Luna'})
        self.assertEqual(response.data['count'], 1)
        for params in [{'status': 'invalid'}, {'pet': 'bad'}, {'date_from': 'bad'},
                       {'ordering': 'owner__email'}, {'page_size': 101}, {'page': 'bad'}]:
            self.assertEqual(self.client.get('/api/appointments/', params).status_code, 400)
        other = CustomUser.objects.create(email='filter@other.test')
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get('/api/appointments/', {'clinic': self.clinic.pk}).data['count'], 0)
        other.is_superuser = True
        other.save()
        self.assertEqual(self.client.get('/api/appointments/', {'search': 'missing'}).data['count'], 0)
        self.assertEqual(self.client.get('/api/appointments/', {'search': 'Luna'}).data['count'], 1)

    def test_cancel_records_transport_rejection_and_disallows_repeat(self):
        payload = self.payload(10)
        payload['transport'] = {'pickup_address': 'Example'}
        response = self.client.post('/api/appointments/', payload, format='json')
        appointment_id = response.data['id']
        cancelled = self.client.post(f'/api/appointments/{appointment_id}/cancel/')
        self.assertEqual(cancelled.status_code, 200)
        appointment = Appointment.objects.get(pk=appointment_id)
        self.assertEqual(appointment.transport.history.count(), 1)
        self.assertEqual(self.client.post(f'/api/appointments/{appointment_id}/cancel/').status_code, 400)
        self.assertEqual(self.client.post(f'/api/appointments/{appointment_id}/reschedule/',
                         {'starts_at': self.payload(12)['starts_at']}).status_code, 400)

    def test_service_and_pet_lifecycle_permissions(self):
        from apps.clinics.models import ClinicMembership
        service_url = f'/api/services/{self.service.pk}/'
        self.assertEqual(self.client.patch(service_url, {'name': 'Forbidden'}).status_code, 403)
        self.assertEqual(self.client.delete(service_url).status_code, 403)
        self.client.post('/api/appointments/', self.payload(10))
        self.assertEqual(self.client.delete(f'/api/pets/{self.pet.pk}/').status_code, 400)
        ClinicMembership.objects.create(clinic=self.clinic, user=self.user, role=ClinicMembership.Role.ADMIN)
        self.assertEqual(self.client.patch(service_url, {'duration_minutes': 90}).status_code, 400)
        self.assertEqual(self.client.patch(service_url, {'name': 'Renamed'}).status_code, 200)
        self.assertEqual(self.client.delete(service_url).status_code, 204)
        other_pet = self.client.post('/api/pets/', {'name': 'Rex', 'species': 'dog'}).data
        self.assertEqual(self.client.delete(f"/api/pets/{other_pet['id']}/").status_code, 204)
