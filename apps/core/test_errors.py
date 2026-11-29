from django.test import TestCase
from rest_framework.exceptions import (
    NotAuthenticated, PermissionDenied, NotFound, Throttled, ValidationError,
)
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.views import APIView

from apps.users.models import CustomUser
from .exceptions import SlotConflict


class ErrorContractTests(TestCase):
    def test_all_error_statuses_have_stable_envelope(self):
        for exception, status, code in [
            (ValidationError({"name": ["Required."]}), 400, "validation_error"),
            (NotAuthenticated(), 401, "not_authenticated"),
            (PermissionDenied(), 403, "permission_denied"),
            (NotFound(), 404, "not_found"),
            (SlotConflict(), 409, "slot_conflict"),
            (Throttled(wait=30), 429, "throttled"),
        ]:
            class FailureView(APIView):
                permission_classes = []

                def get(self, request):
                    raise exception

            with self.subTest(status=status):
                response = FailureView.as_view()(APIRequestFactory().get("/"))
                self.assertEqual(response.status_code, status)
                self.assertEqual(set(response.data), {"code", "detail", "fields"})
                self.assertEqual(response.data["code"], code)
                if status == 400:
                    self.assertEqual(response.data["fields"], {"name": ["Required."]})
                if status == 429:
                    self.assertEqual(response["Retry-After"], "30")

    def test_duplicate_email_is_conflict_case_insensitively(self):
        CustomUser.objects.create(email="owner@example.com")
        client = APIClient()
        for email in ["owner@example.com", "OWNER@example.com"]:
            response = client.post("/api/auth/register/", {
                "email": email, "first_name": "Owner", "last_name": "Demo",
                "password": "StrongPassword444!",
            })
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.data, {
                "code": "email_exists", "detail": "An account with this email already exists.",
                "fields": {},
            })

    def test_login_error_uses_envelope(self):
        response = APIClient().post("/api/auth/login/", {"email": "missing@example.com", "password": "bad"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "validation_error")
