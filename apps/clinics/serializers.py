import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from apps.booking.availability import WEEKDAYS
from rest_framework import serializers
from .models import Clinic, ClinicMembership

class ClinicSerializer(serializers.ModelSerializer):
    latitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90, allow_null=True, required=False, write_only=True)
    longitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180, allow_null=True, required=False, write_only=True)

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise serializers.ValidationError("Use a valid IANA timezone.")
        return value

    def validate_opening_hours(self, value):
        if not isinstance(value, dict) or set(value) - set(WEEKDAYS):
            raise serializers.ValidationError("Use weekday keys mon through sun.")
        for windows in value.values():
            if not isinstance(windows, list):
                raise serializers.ValidationError("Each day must contain a list of intervals.")
            previous = None
            for window in windows:
                if (not isinstance(window, list) or len(window) != 2
                    or any(not isinstance(t, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", t) for t in window)
                    or window[0] >= window[1] or previous is not None and window[0] < previous):
                    raise serializers.ValidationError("Use sorted, non-overlapping HH:MM intervals.")
                previous = window[1]
        return value

    def validate(self, attrs):
        if "is_active" in attrs and not self.context["request"].user.is_superuser:
            if self.instance and attrs["is_active"] != self.instance.is_active:
                raise serializers.ValidationError(
                    {"is_active": "Only a system administrator can change clinic activation."}
                )
        return attrs

    class Meta:
        model = Clinic
        fields = ["id", "name", "email", "phone", "address", "city", "country",
                  "description", "opening_hours", "timezone", "latitude", "longitude", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

class ClinicMembershipSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", read_only=True)
    class Meta:
        model = ClinicMembership
        fields = ["id", "clinic", "user", "user_email", "role", "is_active"]
        read_only_fields = ["id", "clinic", "user", "user_email"]

    def validate(self, attrs):
        obj = self.instance
        if obj and obj.role == ClinicMembership.Role.ADMIN and obj.is_active:
            will_be_admin = attrs.get("role", obj.role) == ClinicMembership.Role.ADMIN
            will_be_active = attrs.get("is_active", obj.is_active)
            if not (will_be_admin and will_be_active):
                another = ClinicMembership.objects.filter(
                    clinic=obj.clinic, role=ClinicMembership.Role.ADMIN,
                    is_active=True,
                ).exclude(pk=obj.pk).exists()
                if not another:
                    raise serializers.ValidationError("Cannot remove the last clinic administrator.")
        return attrs
