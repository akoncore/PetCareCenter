from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from apps.clinics.models import Clinic, ClinicMembership
from apps.users.models import CustomUser
from .models import Service
from .statuses import TransportStatus, OnSitePaymentStatus


class OwnerJourneyTests(TestCase):
    def setUp(self):
        self.clinic = Clinic.objects.create(name='Journey', email='journey@clinic.test')
        self.service = Service.objects.create(clinic=self.clinic, name='Checkup')
        self.staff = CustomUser.objects.create(email='staff@journey.test')
        self.driver = CustomUser.objects.create(email='driver@journey.test')
        ClinicMembership.objects.create(clinic=self.clinic, user=self.staff, role=ClinicMembership.Role.STAFF)
        ClinicMembership.objects.create(clinic=self.clinic, user=self.driver, role=ClinicMembership.Role.TRANSPORT)
        self.client = APIClient()

    def test_registration_to_completed_visit_and_return(self):
        account = {'email': 'owner@journey.test', 'first_name': 'Pet', 'last_name': 'Owner', 'password': 'StrongPassword444!'}
        self.assertEqual(self.client.post('/api/auth/register/', account).status_code, 201)
        login = self.client.post('/api/auth/login/', account)
        self.assertEqual(login.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + login.data['token'])
        pet = self.client.post('/api/pets/', {'name': 'Luna', 'species': 'cat', 'size': 'small'})
        self.assertEqual(pet.status_code, 201)
        slots = self.client.get(f'/api/clinics/{self.clinic.pk}/slots/', {
            'service': self.service.pk, 'date': timezone.now().date() + timedelta(days=2),
        })
        self.assertEqual(slots.status_code, 200)
        appointment = self.client.post('/api/appointments/', {
            'clinic': self.clinic.pk, 'service': self.service.pk, 'pet': pet.data['id'],
            'starts_at': slots.data['slots'][0]['starts_at'], 'transport': {'pickup_address': 'Demo street'},
        }, format='json')
        self.assertEqual(appointment.status_code, 201, appointment.data)
        trip = appointment.data['transport']['id']
        self.client.credentials()
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post(f'/api/transport/{trip}/advance/', {
            'status': TransportStatus.CONFIRMED, 'assigned_driver': self.driver.pk,
        }).status_code, 200)
        self.client.force_authenticate(self.driver)
        for status in [TransportStatus.PICKED_UP, TransportStatus.AT_CLINIC, TransportStatus.RETURNED]:
            self.assertEqual(self.client.post(f'/api/transport/{trip}/advance/', {'status': status}).status_code, 200)
        self.client.force_authenticate(self.staff)
        response = self.client.post(f"/api/appointments/{appointment.data['id']}/complete/", {
            'payment_status': OnSitePaymentStatus.PAID,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['payment_status'], OnSitePaymentStatus.PAID)

    def test_deactivated_user_and_revoked_membership_lose_access(self):
        token = Token.objects.create(user=self.staff)
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + token.key)
        self.assertEqual(self.client.get('/api/overview/').status_code, 200)
        ClinicMembership.objects.filter(user=self.staff).update(is_active=False)
        self.assertEqual(self.client.get('/api/overview/').status_code, 403)
        self.staff.is_active = False
        self.staff.save()
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)
