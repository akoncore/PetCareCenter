from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.clinics.models import Clinic, ClinicMembership
from apps.pets.models import Pet
from apps.users.models import CustomUser
from .models import Appointment, Service, TransportRequest
from .statuses import TransportStatus as S


class TransportTransitionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = CustomUser.objects.create(email="admin@states.test")
        cls.driver = CustomUser.objects.create(email="driver@states.test")
        cls.clinic = Clinic.objects.create(name="States", email="clinic@states.test")
        ClinicMembership.objects.create(user=cls.admin, clinic=cls.clinic, role=ClinicMembership.Role.ADMIN)
        ClinicMembership.objects.create(user=cls.driver, clinic=cls.clinic, role=ClinicMembership.Role.TRANSPORT)
        pet = Pet.objects.create(owner=cls.admin, name="Luna", species="cat")
        service = Service.objects.create(clinic=cls.clinic, name="Exam")
        appointment = Appointment.objects.create(
            owner=cls.admin, clinic=cls.clinic, pet=pet, service=service,
            starts_at=timezone.now() + timedelta(days=1),
        )
        cls.transport = TransportRequest.objects.create(
            appointment=appointment, pickup_address="Example", assigned_driver=cls.driver,
        )

    def test_all_pairs_of_states(self):
        permitted = {
            (S.REQUESTED, S.CONFIRMED), (S.REQUESTED, S.REJECTED),
            (S.CONFIRMED, S.PICKED_UP), (S.PICKED_UP, S.AT_CLINIC),
            (S.AT_CLINIC, S.RETURNED),
        }
        client = APIClient()
        for before in S:
            client.force_authenticate(self.driver if before == S.REQUESTED else self.admin)
            for after in S:
                with self.subTest(before=before, after=after):
                    TransportRequest.objects.filter(pk=self.transport.pk).update(status=before)
                    response = client.post(f"/api/transport/{self.transport.pk}/advance/", {
                        "status": after, "assigned_driver": self.driver.pk, "rejection_reason": "Unavailable",
                    })
                    accepted = (before, after) in permitted
                    self.assertEqual(response.status_code, 200 if accepted else 400, response.data)
                    self.transport.refresh_from_db()
                    self.assertEqual(self.transport.status, after if accepted else before)

    def test_legacy_status_data_migration_in_both_directions(self):
        from importlib import import_module
        from django.apps import apps
        from django.db import connection

        migration = import_module('apps.booking.migrations.0002_alter_transportrequest_status')
        for old, new in [('returning', S.AT_CLINIC), ('completed', S.RETURNED)]:
            with self.subTest(old=old):
                TransportRequest.objects.filter(pk=self.transport.pk).update(status=old)
                migration.forwards(apps, connection.schema_editor())
                self.transport.refresh_from_db()
                self.assertEqual(self.transport.status, new)
                migration.backwards(apps, connection.schema_editor())
                self.transport.refresh_from_db()
                self.assertEqual(self.transport.status, old)
