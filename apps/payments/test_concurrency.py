from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import skipUnless
from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient
from apps.booking.models import Appointment, Service
from apps.clinics.models import Clinic, ClinicMembership
from apps.pets.models import Pet
from apps.users.models import CustomUser
from .models import Payment, PaymentEvent


@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks.')
class PaymentRaceTests(TransactionTestCase):
    def test_double_creation_and_mark_paid_are_idempotent(self):
        owner = CustomUser.objects.create(email='race@payment.test')
        staff = CustomUser.objects.create(email='race@staff.test')
        clinic = Clinic.objects.create(name='Race', email='race@payment.clinic')
        ClinicMembership.objects.create(user=staff, clinic=clinic, role=ClinicMembership.Role.STAFF)
        pet = Pet.objects.create(owner=owner, name='Luna', species='cat')
        service = Service.objects.create(clinic=clinic, name='Exam')
        appointment = Appointment.objects.create(owner=owner, clinic=clinic, pet=pet, service=service,
            starts_at=timezone.now()+timedelta(days=2), price_snapshot=100)

        def parallel(user, url, data):
            barrier = Barrier(2)
            def send(_):
                try:
                    client = APIClient()
                    client.force_authenticate(user)
                    barrier.wait(timeout=10)
                    return client.post(url, data, HTTP_IDEMPOTENCY_KEY='race').status_code
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:
                return sorted(pool.map(send, range(2)))

        self.assertEqual(parallel(owner, '/api/payments/', {'appointment': appointment.pk}), [200, 201])
        payment = Payment.objects.get()
        self.assertEqual(parallel(staff, f'/api/payments/{payment.pk}/mark-paid/', {}), [200, 200])
        self.assertEqual(PaymentEvent.objects.filter(payment=payment, to_status=Payment.Status.PAID).count(), 1)
