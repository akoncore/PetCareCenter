from datetime import timedelta
from types import SimpleNamespace
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient
from apps.clinics.models import Clinic, ClinicMembership
from apps.pets.models import Pet
from apps.users.models import CustomUser
from .models import Appointment, Service, TransportRequest
from .serializers import TransportSerializer
from .statuses import TransportStatus as S


class TransportDetailsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = CustomUser.objects.create(email="owner@details.test")
        cls.admin = CustomUser.objects.create(email="admin@details.test")
        cls.driver = CustomUser.objects.create(email="driver@details.test")
        clinic = Clinic.objects.create(name="Details", email="clinic@details.test", address="10 Clinic St")
        for user, role in [(cls.admin, ClinicMembership.Role.ADMIN), (cls.driver, ClinicMembership.Role.TRANSPORT)]:
            ClinicMembership.objects.create(user=user, clinic=clinic, role=role)
        pet = Pet.objects.create(owner=cls.owner, name="Luna", species="cat")
        service = Service.objects.create(clinic=clinic, name="Exam")
        cls.appointment = Appointment.objects.create(
            owner=cls.owner, clinic=clinic, pet=pet, service=service,
            starts_at=timezone.now() + timedelta(days=1),
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def create_transport(self):
        response = self.client.post('/api/transport/', {
            'appointment': self.appointment.pk, 'pickup_address': 'Example 1',
            'contact_phone': '+77000000000',
        })
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['return_address'], 'Example 1')
        self.assertEqual(response.data['pet_name'], 'Luna')
        self.assertIsNotNone(response.data['starts_at'])
        return TransportRequest.objects.get(pk=response.data['id'])

    def test_booking_and_transport_use_the_booked_clinics_address(self):
        appointment = self.client.get(f'/api/appointments/{self.appointment.pk}/')
        self.assertEqual(appointment.status_code, 200, appointment.data)
        self.assertEqual(appointment.data['clinic_address'], '10 Clinic St')

        response = self.client.post('/api/transport/', {
            'appointment': self.appointment.pk,
            'pickup_address': 'Example 1',
            'clinic_address': 'Ignored address',
        })
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['clinic_address'], '10 Clinic St')
        self.assertEqual(response.data['return_address'], 'Example 1')
        self.assertEqual(response.data['contact_phone'], '')

    def test_owner_transport_list_identifies_appointment(self):
        item = self.create_transport()
        self.client.force_authenticate(self.owner)
        response = self.client.get('/api/transport/')
        self.assertEqual(response.status_code, 200)
        data = response.data['results'][0]
        self.assertEqual(data['id'], item.pk)
        self.assertEqual(data['pet_name'], 'Luna')
        self.assertIsNotNone(data['starts_at'])

    def test_transport_cannot_be_created_after_appointment_is_cancelled(self):
        serializer = TransportSerializer(
            data={
                'appointment': self.appointment.pk,
                'pickup_address': 'Example 1',
                'contact_phone': '+77000000000',
            },
            context={'request': SimpleNamespace(user=self.owner)},
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        response = self.client.post(f'/api/appointments/{self.appointment.pk}/cancel/')
        self.assertEqual(response.status_code, 200, response.data)

        with self.assertRaises(ValidationError) as error:
            serializer.save()
        self.assertEqual(error.exception.detail['appointment'], 'Appointment is not active.')
        self.assertFalse(TransportRequest.objects.filter(appointment=self.appointment).exists())

    def test_pickup_address_required(self):
        response = self.client.post('/api/transport/', {
            'appointment': self.appointment.pk, 'contact_phone': '+77000000000',
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['fields']['pickup_address'], ['Pickup address is required.'])

    def test_rejection_requires_reason_and_keeps_booking(self):
        item = self.create_transport()
        self.client.force_authenticate(self.admin)
        url = f'/api/transport/{item.pk}/advance/'
        self.assertEqual(self.client.post(url, {'status': S.REJECTED}).status_code, 400)
        self.assertEqual(item.history.count(), 0)
        response = self.client.post(url, {'status': S.REJECTED, 'rejection_reason': 'No driver'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(item.history.get().note, 'No driver')
        self.appointment.refresh_from_db()
        self.assertEqual(self.appointment.status, Appointment.Status.BOOKED)
        self.assertEqual(self.client.post(url, {'status': S.CONFIRMED}).status_code, 400)
        self.assertEqual(item.history.count(), 1)

    def test_private_notes_not_exposed_to_driver(self):
        item = self.create_transport()
        self.client.force_authenticate(self.admin)
        response = self.client.post(f'/api/transport/{item.pk}/advance/', {
            'status': S.CONFIRMED, 'assigned_driver': self.driver.pk, 'staff_notes': 'Private note',
        })
        self.assertEqual(response.status_code, 200, response.data)
        for user in [self.owner, self.admin]:
            self.client.force_authenticate(user)
            data = self.client.get(f'/api/transport/{item.pk}/').data
            self.assertEqual(data['staff_notes'], 'Private note')
            self.assertEqual(data['history'][0]['note'], 'Private note')
        self.client.force_authenticate(self.driver)
        data = self.client.get(f'/api/transport/{item.pk}/').data
        self.assertNotIn('staff_notes', data)
        self.assertNotIn('rejection_reason', data)
        self.assertNotIn('note', data['history'][0])
        self.assertEqual(data['pickup_address'], 'Example 1')

    def test_only_staff_can_mark_on_site_payment_at_completion(self):
        from .statuses import OnSitePaymentStatus
        url = f'/api/appointments/{self.appointment.pk}/complete/'
        self.assertEqual(self.client.post(url, {'payment_status': OnSitePaymentStatus.PAID}).status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(url, {'payment_status': 'invalid'}).status_code, 400)
        response = self.client.post(url, {'payment_status': OnSitePaymentStatus.PAID})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['payment_status'], OnSitePaymentStatus.PAID)
