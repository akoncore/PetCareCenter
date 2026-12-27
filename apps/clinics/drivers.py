"""A driver publishes one vehicle across their active clinic memberships."""
from django.db import transaction
from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ClinicMembership, DriverProfile


def active_drivers():
    return ClinicMembership.objects.filter(
        role=ClinicMembership.Role.TRANSPORT, is_active=True,
        user__is_active=True, clinic__is_active=True,
    )


def available_drivers(clinic_id, owner_id):
    # Do not publish an account before its driver has set up a vehicle.
    return DriverProfile.objects.filter(
        user_id__in=active_drivers().filter(clinic_id=clinic_id).values("user_id"),
        accepting_requests=True,
    ).exclude(
        Q(user_id=owner_id) | Q(user__first_name="") | Q(user__last_name="") |
        Q(vehicle_model="") | Q(vehicle_color="") | Q(license_plate="") | Q(phone="")
    ).select_related("user").order_by(
        "user__first_name", "user__last_name", "user_id"
    )


class DriverOptionSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="user_id", read_only=True)
    first_name = serializers.CharField(source="user.first_name", max_length=100)
    last_name = serializers.CharField(source="user.last_name", max_length=150)
    vehicle_model = serializers.CharField(max_length=80)
    vehicle_color = serializers.CharField(max_length=40)


class TripDriverSerializer(DriverOptionSerializer):
    license_plate = serializers.CharField(max_length=20)
    phone = serializers.RegexField(r"^\+?[0-9() -]{7,39}$", max_length=40)

    def validate_phone(self, value):
        if not 7 <= sum(c.isdigit() for c in value) <= 15:
            raise serializers.ValidationError("Enter a valid phone number.")
        return value

    def validate_license_plate(self, value):
        return value.upper()


class DriverProfileSerializer(TripDriverSerializer):
    accepting_requests = serializers.BooleanField()


class DriverProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def profile(self, user):
        if not active_drivers().filter(user=user).exists():
            raise PermissionDenied("An active driver account is required.")
        return DriverProfile.objects.filter(user=user).first() or DriverProfile(user=user)

    @extend_schema(responses=DriverProfileSerializer)
    def get(self, request):
        return Response(DriverProfileSerializer(self.profile(request.user)).data)

    @extend_schema(request=DriverProfileSerializer, responses=DriverProfileSerializer)
    @transaction.atomic
    def patch(self, request):
        user = request.user
        profile = self.profile(user)
        # The first save requires a complete vehicle. Later edits can be partial.
        form = DriverProfileSerializer(data=request.data, partial=bool(profile.pk))
        form.is_valid(raise_exception=True)
        fields = dict(form.validated_data)
        names = fields.pop("user", {})
        if names:
            for key, value in names.items():
                setattr(user, key, value)
            user.save(update_fields=list(names))
        profile, _ = DriverProfile.objects.update_or_create(user=user, defaults=fields)
        return Response(DriverProfileSerializer(profile).data)
