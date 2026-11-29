from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from apps.booking.models import Appointment, Service
from apps.pets.models import Pet
from apps.users.models import CustomUser
from .models import Clinic, ClinicMembership


class OverviewTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create(email='staff@overview.test')
        self.owner = CustomUser.objects.create(email='owner@overview.test')
        self.clinic = Clinic.objects.create(name='Overview', email='overview@clinic.test')
        self.other = Clinic.objects.create(name='Other', email='other@clinic.test')
        ClinicMembership.objects.create(user=self.user, clinic=self.clinic, role=ClinicMembership.Role.STAFF)
        self.pet = Pet.objects.create(owner=self.owner, name='Luna', species='cat')
        self.service = Service.objects.create(clinic=self.clinic, name='Exam')
        self.client = APIClient()

    def test_permissions_and_clinic_isolation(self):
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get('/api/overview/').status_code, 403)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get('/api/overview/', {'clinic': self.other.pk}).status_code, 403)
        response = self.client.get('/api/overview/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['clinic'], self.clinic.pk)

    def test_query_count_does_not_grow(self):
        self.client.force_authenticate(self.user)
        with self.assertNumQueries(3):
            self.assertEqual(self.client.get('/api/overview/').status_code, 200)
        Appointment.objects.bulk_create([
            Appointment(owner=self.owner, clinic=self.clinic, pet=self.pet, service=self.service,
                        starts_at=timezone.now() + timedelta(days=2, hours=i)) for i in range(20)
        ])
        with self.assertNumQueries(3):
            response = self.client.get('/api/overview/')
        self.assertEqual(len(response.data['appointments']), 20)
        self.assertEqual(response.data['counters']['total'], 20)

    def test_me_role_and_driver_directory_permissions(self):
        driver = CustomUser.objects.create(email='driver@directory.test', first_name='Driver')
        membership = ClinicMembership.objects.create(user=driver, clinic=self.clinic, role=ClinicMembership.Role.TRANSPORT)
        url = f'/api/clinics/{self.clinic.pk}/drivers/'
        for user in [self.owner, driver]:
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_authenticate(self.user)
        with self.assertNumQueries(3):
            response = self.client.get(url)
        self.assertEqual(response.data, [{'id': driver.pk, 'first_name': 'Driver', 'last_name': ''}])
        me = self.client.get('/api/auth/me/').data
        self.assertEqual(me['role'], 'staff')
        self.assertEqual(len(me['memberships']), 1)
        changed = self.client.patch('/api/auth/me/', {'role': 'admin'})
        self.assertEqual(changed.data['role'], 'staff')
        membership.is_active = False
        membership.save()
        self.assertEqual(self.client.get(url).data, [])
        self.client.force_authenticate(driver)
        self.assertEqual(self.client.get('/api/auth/me/').data['role'], 'owner')
