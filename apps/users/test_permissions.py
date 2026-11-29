from types import SimpleNamespace
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from apps.clinics.models import Clinic, ClinicMembership
from .models import CustomUser
from .permissions import IsOwnerPet, IsClinicAdmin, IsClinicStaff, IsClinicTransport, get_clinic_membership


class PermissionBoundaryTests(TestCase):
    def test_clinic_role_matrix_rejects_wrong_clinic_role_and_assignment(self):
        user = CustomUser.objects.create(email='permissions@example.test')
        clinic = Clinic.objects.create(name='Permissions', email='permissions@clinic.test')
        membership = ClinicMembership.objects.create(user=user, clinic=clinic, role=ClinicMembership.Role.STAFF)
        request = SimpleNamespace(user=user)
        view = SimpleNamespace(kwargs={'clinic_pk': clinic.pk})
        own = SimpleNamespace(owner_id=user.pk, clinic_id=clinic.pk, transport_assignee_id=user.pk)
        foreign = SimpleNamespace(owner_id=user.pk + 1, clinic_id=clinic.pk + 1, transport_assignee_id=user.pk + 1)
        self.assertTrue(IsOwnerPet().has_permission(request, view))
        self.assertTrue(IsOwnerPet().has_object_permission(request, view, own))
        self.assertFalse(IsOwnerPet().has_object_permission(request, view, foreign))
        for role, permission in [(ClinicMembership.Role.STAFF, IsClinicStaff),
                                 (ClinicMembership.Role.ADMIN, IsClinicAdmin),
                                 (ClinicMembership.Role.TRANSPORT, IsClinicTransport)]:
            membership.role = role
            membership.save()
            self.assertTrue(permission().has_permission(request, view))
            self.assertTrue(permission().has_object_permission(request, view, own))
            self.assertFalse(permission().has_object_permission(request, view, foreign))
            membership.is_active = False
            membership.save()
            self.assertFalse(permission().has_permission(request, view))
            membership.is_active = True
        self.assertIsNone(get_clinic_membership(request, SimpleNamespace(kwargs={})))
        request.user = AnonymousUser()
        self.assertFalse(IsOwnerPet().has_permission(request, view))
        self.assertIsNone(get_clinic_membership(request, view))
