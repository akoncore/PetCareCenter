from io import StringIO
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from apps.booking.models import Service
from apps.pets.models import Pet
from apps.users.models import CustomUser
from .models import Clinic, ClinicMembership


class SeedDemoTests(TestCase):
    @override_settings(DEBUG=False)
    def test_production_requires_force(self):
        with self.assertRaises(CommandError):
            call_command('seed_demo', stdout=StringIO())
        self.assertEqual(Clinic.objects.count(), 0)
        call_command('seed_demo', force=True, stdout=StringIO())
        self.assertEqual(Clinic.objects.count(), 1)

    @override_settings(DEBUG=True)
    def test_idempotent_and_does_not_reset_passwords(self):
        call_command('seed_demo', stdout=StringIO())
        owner = CustomUser.objects.get(email='owner1@petcare.example')
        password_hash = owner.password
        call_command('seed_demo', password='DifferentPassword444!', stdout=StringIO())
        owner.refresh_from_db()
        self.assertEqual(owner.password, password_hash)
        self.assertEqual(CustomUser.objects.count(), 5)
        self.assertEqual(ClinicMembership.objects.count(), 3)
        self.assertEqual(Pet.objects.count(), 2)
        self.assertEqual(Service.objects.count(), 4)
