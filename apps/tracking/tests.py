from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from apps.booking.models import Appointment, Service, TransportRequest
from apps.clinics.models import Clinic, ClinicMembership
from apps.pets.models import Pet
from apps.users.models import CustomUser
from .models import LocationPing, LatestLocation


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class TrackingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = CustomUser.objects.create(email='owner@track.test')
        self.driver = CustomUser.objects.create(email='driver@track.test')
        self.other = CustomUser.objects.create(email='other@track.test')
        self.clinic = Clinic.objects.create(name='Track', email='track@clinic.test', latitude=43.2, longitude=76.9)
        ClinicMembership.objects.create(user=self.driver, clinic=self.clinic, role=ClinicMembership.Role.TRANSPORT)
        pet = Pet.objects.create(owner=self.owner, name='Luna', species='cat')
        service = Service.objects.create(clinic=self.clinic, name='Exam')
        appointment = Appointment.objects.create(owner=self.owner, clinic=self.clinic, pet=pet, service=service,
                                                 starts_at=timezone.now()+timedelta(days=1))
        self.trip = TransportRequest.objects.create(appointment=appointment, assigned_driver=self.driver,
            pickup_address='Example', status=TransportRequest.Status.CONFIRMED,
            pickup_latitude=43.1, pickup_longitude=76.8, return_latitude=43.1, return_longitude=76.8)
        self.client = APIClient()
        self.client.force_authenticate(self.driver)
        self.url = f'/api/transport/{self.trip.pk}/location/'

    def send(self):
        return self.client.post(self.url, {'lat': '43.000000', 'lng': '76.000000', 'accuracy': 5, 'speed': 10})

    def test_location_and_eta_are_visible_only_during_active_trip(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.send().status_code, 201)
        self.assertEqual(LocationPing.objects.count(), 1)
        self.assertEqual(LatestLocation.objects.count(), 1)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.send().status_code, 403)
        for state in [TransportRequest.Status.CONFIRMED, TransportRequest.Status.PICKED_UP, TransportRequest.Status.AT_CLINIC]:
            TransportRequest.objects.filter(pk=self.trip.pk).update(status=state)
            response = self.client.get(f'/api/transport/{self.trip.pk}/eta/')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertGreater(response.data['distance_m'], 0)
        TransportRequest.objects.filter(pk=self.trip.pk).update(status=TransportRequest.Status.RETURNED)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.get(f'/api/transport/{self.trip.pk}/eta/').status_code, 403)
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.send().status_code, 400)

    def test_foreign_trip_validation_and_missing_coordinates(self):
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.send().status_code, 403)
        self.client.force_authenticate(self.driver)
        for payload in [{'lat': 91, 'lng': 0}, {'lat': 0, 'lng': 181}, {'lat': 0, 'lng': 0, 'accuracy': -1},
                        {'lat': 0, 'lng': 0, 'speed': 'inf'}]:
            self.assertEqual(self.client.post(self.url, payload).status_code, 400)
        self.send()
        TransportRequest.objects.filter(pk=self.trip.pk).update(pickup_latitude=None)
        self.assertEqual(self.client.get(f'/api/transport/{self.trip.pk}/eta/').status_code, 400)
        self.assertNotIn('latitude', self.client.get(f'/api/clinics/{self.clinic.pk}/').data)

    @override_settings(LOCATION_RATE='1/min')
    def test_rate_limit_and_retention(self):
        self.assertEqual(self.send().status_code, 201)
        self.assertEqual(self.send().status_code, 429)
        old = timezone.now()-timedelta(days=31)
        LocationPing.objects.update(recorded_at=old)
        LatestLocation.objects.update(recorded_at=old)
        call_command('purge_locations', stdout=StringIO())
        self.assertEqual(LocationPing.objects.count(), 0)
        self.assertEqual(LatestLocation.objects.count(), 0)
        with override_settings(LOCATION_RETENTION_DAYS=0), self.assertRaises(CommandError):
            call_command('purge_locations', stdout=StringIO())

    def test_provider_defaults_and_delivery_failure(self):
        from .providers import MockGeocoder, get_router
        from .services import publish_location
        from rest_framework.exceptions import APIException
        self.assertIsNone(MockGeocoder().geocode('Unknown address'))
        self.assertEqual(get_router().route((0, 0), (0, 0))['distance_m'], 0)
        with override_settings(ROUTER_PROVIDER='osrm'), self.assertRaises(APIException):
            get_router().route((0, 0), (1, 1))
        with patch('apps.tracking.services.get_channel_layer', side_effect=RuntimeError('offline')):
            with self.assertLogs('petcare.tracking', level='ERROR'):
                publish_location(self.trip.pk, '0', '0')
