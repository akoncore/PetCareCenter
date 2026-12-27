from django.test import TestCase, override_settings
from apps.clinics.models import Clinic
from django.contrib.auth import get_user_model


@override_settings(OPEN_TEAM_REGISTRATION=True, CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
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

    def test_missing_clinic(self):
        self.assertEqual(self.signup("clinic_staff").status_code, 400)
        self.assertFalse(get_user_model().objects.filter(email="clinic_staff@example.test").exists())

    def test_can_disable_open_enrollment(self):
        Clinic.objects.create(name="Clinic", email="clinic@example.test")
        with self.settings(OPEN_TEAM_REGISTRATION=False):
            self.assertEqual(self.signup("clinic_staff").status_code, 400)
