from django.test import TestCase, override_settings
from apps.clinics.models import Clinic, ClinicMembership
from django.contrib.auth import get_user_model


@override_settings(OPEN_TEAM_REGISTRATION=True, TEAM_DEMO_ONLY=False,
                   CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class TeamRegistrationTests(TestCase):
    def signup(self, role):
        data = dict(email=f"{role}@example.test", first_name="Alex", last_name="Test",
                    password="Strong-Pass928!", team_role=role)
        return self.client.post("/api/auth/register/", data)

    def test_roles(self):
        Clinic.objects.create(name="Clinic", email="clinic@example.test")
        for role, expected in [("clinic_staff", "staff"), ("clinic_transport", "driver")]:
            response = self.signup(role)
            self.assertEqual(response.status_code, 201, response.content)
            login = self.client.post("/api/auth/login/", {
                "email": f"{role}@example.test", "password": "Strong-Pass928!"})
            self.assertEqual(login.json()["user"]["role"], expected)
        self.assertEqual(self.signup("clinic_admin").status_code, 400)

    def test_empty_test_database_creates_demo_clinic(self):
        self.assertEqual(self.signup("clinic_transport").status_code, 201)
        self.assertEqual(ClinicMembership.objects.get().clinic.name, "PetCare Demo")

    def test_no_active_clinic(self):
        Clinic.objects.create(name="Closed", email="closed@example.test", is_active=False)
        self.assertEqual(self.signup("clinic_staff").status_code, 400)
        self.assertFalse(get_user_model().objects.filter(email="clinic_staff@example.test").exists())

    def test_can_disable_open_enrollment(self):
        Clinic.objects.create(name="Clinic", email="clinic@example.test")
        with self.settings(OPEN_TEAM_REGISTRATION=False):
            self.assertEqual(self.signup("clinic_staff").status_code, 400)

    @override_settings(TEAM_DEMO_ONLY=True)
    def test_demo_signups_need_no_invite_and_cannot_access_other_clinics(self):
        existing = Clinic.objects.create(name="A", email="existing@example.test")
        for role, expected in [("clinic_staff", "staff"), ("clinic_transport", "driver")]:
            response = self.signup(role)
            self.assertEqual(response.status_code, 201, response.content)
            login = self.client.post("/api/auth/login/", {
                "email": f"{role}@example.test", "password": "Strong-Pass928!"})
            user = login.json()["user"]
            self.assertEqual(user["role"], expected)
            self.assertEqual(len(user["memberships"]), 1)
            self.assertEqual(user["memberships"][0]["clinic_name"], "PetCare Demo")
        self.assertFalse(existing.memberships.exists())
        self.assertEqual(Clinic.objects.count(), 2)
        self.assertEqual(self.signup("clinic_admin").status_code, 400)

    @override_settings(TEAM_DEMO_ONLY=True)
    def test_signup_cannot_reactivate_disabled_access(self):
        self.assertEqual(self.signup("clinic_staff").status_code, 201)
        membership = ClinicMembership.objects.get()
        membership.is_active = False
        membership.save()
        self.assertNotEqual(self.signup("clinic_staff").status_code, 201)
        membership.refresh_from_db()
        self.assertFalse(membership.is_active)
        membership.clinic.is_active = False
        membership.clinic.save()
        self.assertEqual(self.signup("clinic_transport").status_code, 400)
        self.assertEqual(ClinicMembership.objects.count(), 1)
