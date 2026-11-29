from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless

from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient
from apps.clinics.models import Clinic
from apps.pets.models import Pet
from apps.users.models import CustomUser
from .models import Appointment, Service


@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks; SQLite skipped.')
class BookingRaceTests(TransactionTestCase):
    def test_two_parallel_reservations_have_one_winner(self):
        user = CustomUser.objects.create(email='race@owner.test')
        clinic = Clinic.objects.create(name='Race', email='race@clinic.test')
        pet = Pet.objects.create(owner=user, name='Luna', species='cat')
        service = Service.objects.create(clinic=clinic, name='Exam')
        payload = {'clinic': clinic.pk, 'pet': str(pet.pk), 'service': service.pk,
                   'starts_at': (timezone.now() + timedelta(days=2)).isoformat()}
        barrier = Barrier(2)

        def reserve():
            try:
                client = APIClient()
                client.force_authenticate(user)
                barrier.wait(timeout=10)
                return client.post('/api/appointments/', payload).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: reserve(), range(2)))
        self.assertEqual(sorted(results), [201, 409])
        self.assertEqual(Appointment.objects.count(), 1)
