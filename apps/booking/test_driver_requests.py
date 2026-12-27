from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.clinics.models import Clinic, ClinicMembership, DriverProfile
from apps.pets.models import Pet
from apps.users.models import CustomUser
from .models import Appointment, Service, TransportRequest


class DirectDriverTests(TestCase):
    profile_url = "/api/auth/driver-profile/"
    details = dict(first_name="Arman", last_name="Serik", vehicle_model="Toyota Camry",
                   vehicle_color="White", license_plate="123abc02", phone="+77010001234",
                   accepting_requests=True)

    def setUp(self):
        self.client = APIClient()
        self.clinic = Clinic.objects.create(name="Central", email="central@example.test")
        self.owner, self.driver, self.other, self.staff = [
            CustomUser.objects.create(email=f"{name}@example.test", first_name=name)
            for name in ["owner", "driver", "other", "staff"]
        ]
        for user in (self.driver, self.other, self.staff):
            ClinicMembership.objects.create(
                clinic=self.clinic, user=user,
                role="clinic_staff" if user == self.staff else "clinic_transport")
        self.appointment = Appointment.objects.create(
            clinic=self.clinic, owner=self.owner, starts_at=timezone.now() + timedelta(days=1),
            pet=Pet.objects.create(name="Luna", owner=self.owner, species="cat"),
            service=Service.objects.create(clinic=self.clinic, name="Exam"))
        self.directory = f"/api/clinics/{self.clinic.pk}/transport-drivers/"
        self.payload = {"appointment": self.appointment.pk, "driver_id": self.driver.pk,
                        "pickup_address": "Abay 1"}

    def configure(self):
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.client.get(self.profile_url).data["vehicle_model"], "")
        result = self.client.patch(self.profile_url, self.details, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["id"], self.driver.pk)
        self.assertEqual(result.data["license_plate"], "123ABC02")
        self.client.force_authenticate(self.owner)

    def request_trip(self):
        self.configure()
        result = self.client.post("/api/transport/", self.payload)
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data["assigned_driver"], self.driver.pk)
        self.assertNotIn("phone", result.data["driver"])
        return f"/api/transport/{result.data['id']}/"

    def test_directory_and_availability(self):
        self.assertIn(self.client.get(self.directory).status_code, [401, 403])
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.patch(self.profile_url, self.details).status_code, 403)
        self.assertEqual(self.client.get(self.directory).data, [])
        self.client.force_authenticate(self.driver)
        for phone in ("---- ---", "abc"):
            self.assertEqual(self.client.patch(self.profile_url, dict(self.details, phone=phone)).status_code, 400)
        self.configure()
        self.assertEqual(self.client.get(self.directory).data, [
            {"id": self.driver.pk, "first_name": "Arman", "last_name": "Serik",
             "vehicle_model": "Toyota Camry", "vehicle_color": "White"}])
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.client.patch(self.profile_url, {"accepting_requests": False},
                                           format="json").status_code, 200)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(self.directory).data, [])
        self.assertEqual(self.client.post("/api/transport/", self.payload).status_code, 400)
        DriverProfile.objects.update(accepting_requests=True)
        self.driver.clinic_memberships.update(is_active=False)
        self.assertEqual(self.client.get(self.directory).data, [])
        self.assertEqual(self.client.post("/api/transport/", self.payload).status_code, 400)

    def test_only_selected_driver_can_answer_and_owner_gets_snapshot(self):
        url = self.request_trip()
        answer = url + "advance/"
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get("/api/transport/").data["count"], 0)
        self.assertEqual(self.client.post(answer, {"status": "confirmed"}).status_code, 404)
        for user in [self.owner, self.staff]:
            self.client.force_authenticate(user)
            self.assertEqual(self.client.post(answer, {"status": "confirmed"}).status_code, 403)
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.client.get("/api/transport/").data["results"][0]["status"], "requested")
        self.assertEqual(self.client.post(answer, {"status": "confirmed",
                                                   "assigned_driver": self.other.pk}).status_code, 400)
        self.assertEqual(self.client.post(answer, {"status": "confirmed"}).status_code, 200)
        self.assertEqual(self.client.post(answer, {"status": "confirmed"}).status_code, 400)
        self.client.patch(self.profile_url, {"license_plate": "000XXX00"}, format="json")
        self.client.force_authenticate(self.owner)
        trip = self.client.get(url).data
        self.assertEqual(trip["status"], "confirmed")
        self.assertEqual(trip["driver"]["license_plate"], "123ABC02")
        self.assertEqual(trip["driver"]["phone"], self.details["phone"])
        self.assertEqual(trip["driver"]["first_name"], "Arman")
        self.assertEqual(trip["history"][0]["actor"], self.driver.pk)
        self.client.force_authenticate(self.staff)
        self.assertNotIn("license_plate", self.client.get(url).data["driver"])
        self.client.force_authenticate(self.driver)
        for state in ["picked_up", "at_clinic", "returned"]:
            self.assertEqual(self.client.post(answer, {"status": state}).status_code, 200)

    def test_nested_booking_rejects_wrong_clinic_and_routes_decline(self):
        self.configure()
        day = timezone.now().date() + timedelta(days=3)
        slots = self.client.get(f"/api/clinics/{self.clinic.pk}/slots/",
                                {"service": self.appointment.service_id, "date": day})
        body = {"clinic": self.clinic.pk, "service": self.appointment.service_id,
                "pet": str(self.appointment.pet_id), "starts_at": slots.data["slots"][0]["starts_at"],
                "transport": {"pickup_address": "Abay 1", "driver_id": self.driver.pk}}
        other = Clinic.objects.create(name="Second", email="second@example.test")
        self.driver.clinic_memberships.update(clinic=other)
        self.assertEqual(self.client.post("/api/appointments/", body, format="json").status_code, 400)
        self.assertEqual(Appointment.objects.count(), 1)
        self.driver.clinic_memberships.update(clinic=self.clinic)
        response = self.client.post("/api/appointments/", body, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["transport"]["assigned_driver"], self.driver.pk)
        url = f"/api/transport/{response.data['transport']['id']}/"
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.client.post(url + "advance/", {"status": "rejected"}).status_code, 400)
        self.assertEqual(self.client.post(url + "advance/", {"status": "rejected",
                                                              "rejection_reason": "Unavailable"}).status_code, 200)
        self.client.force_authenticate(self.owner)
        trip = self.client.get(url).data
        self.assertEqual(trip["rejection_reason"], "Unavailable")
        self.assertNotIn("phone", trip["driver"])

    def test_revoked_driver_and_cancelled_visit(self):
        url = self.request_trip() + "advance/"
        self.client.force_authenticate(self.driver)
        self.driver.clinic_memberships.update(is_active=False)
        self.assertEqual(self.client.post(url, {"status": "confirmed"}).status_code, 404)
        self.driver.clinic_memberships.update(is_active=True)
        Appointment.objects.update(status="cancelled")
        self.assertEqual(self.client.post(url, {"status": "confirmed"}).status_code, 400)
        self.assertEqual(TransportRequest.objects.get().status, "requested")

    def test_incomplete_driver_cannot_be_selected(self):
        self.configure()
        CustomUser.objects.filter(pk=self.driver.pk).update(last_name="")
        self.assertEqual(self.client.get(self.directory).data, [])
        self.assertEqual(self.client.post("/api/transport/", self.payload).status_code, 400)
