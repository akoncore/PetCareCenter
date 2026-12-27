from django.conf import settings
from drf_spectacular.utils import extend_schema_field
from apps.core.contracts import MembershipSummary
from apps.clinics.demo import demo_clinic
from apps.clinics.models import Clinic, ClinicMembership
from django.db import IntegrityError, transaction
from apps.core.exceptions import EmailExists
from django.contrib.auth import get_user_model, password_validation
from rest_framework import serializers
from .models import Invitation

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    memberships = serializers.SerializerMethodField()
    role = serializers.SerializerMethodField()

    @extend_schema_field(MembershipSummary(many=True))
    def get_memberships(self, obj):
        if not hasattr(self, "_membership_rows"):
            self._membership_rows = list(obj.clinic_memberships.filter(
                is_active=True, clinic__is_active=True,
            ).select_related("clinic"))
        return [{"clinic": row.clinic_id, "clinic_name": row.clinic.name, "role": row.role}
                for row in self._membership_rows]

    def get_role(self, obj) -> str:
        if obj.is_superuser:
            return "admin"
        roles = {row["role"] for row in self.get_memberships(obj)}
        for membership, role in [(ClinicMembership.Role.ADMIN, "admin"),
                                 (ClinicMembership.Role.STAFF, "staff"),
                                 (ClinicMembership.Role.TRANSPORT, "driver")]:
            if membership in roles:
                return role
        return "owner"

    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "avatar",
                  "preferred_language", "timezone", "date_joined", "memberships", "role"]
        read_only_fields = ["id", "email", "date_joined"]


class RegistrationSerializer(serializers.ModelSerializer):
    team_role = serializers.ChoiceField(
        choices=[ClinicMembership.Role.STAFF, ClinicMembership.Role.TRANSPORT],
        write_only=True, required=False,
    )
    email = serializers.EmailField(max_length=100)
    password = serializers.CharField(write_only=True, style={"input_type": "password"}, min_length=8)

    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "team_role", "password"]
        read_only_fields = ["id"]

    def validate_team_role(self, value):
        if not settings.OPEN_TEAM_REGISTRATION:
            raise serializers.ValidationError("Team registration requires an invitation.")
        return value

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise EmailExists()
        return value

    def validate_password(self, value):
        password_validation.validate_password(value)
        return value

    def create(self, validated_data):
        try:
            with transaction.atomic():
                role = validated_data.pop("team_role", None)
                user = User.objects.create_user(**validated_data)
                if role:
                    if settings.TEAM_DEMO_ONLY or not Clinic.objects.exists():
                        clinic = demo_clinic()
                    else:
                        clinic = Clinic.objects.filter(is_active=True).order_by("name", "pk").first()
                    if clinic is None or not clinic.is_active:
                        raise serializers.ValidationError({"team_role": "No active clinic is available."})
                    ClinicMembership.objects.create(user=user, clinic=clinic, role=role)
                return user
        except IntegrityError:
            if User.objects.filter(email__iexact=validated_data["email"]).exists():
                raise EmailExists()
            raise


class InvitationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invitation
        fields = ["id", "email", "clinic", "role", "invited_by",
                  "expires_at", "accepted_at", "created_at"]
        read_only_fields = ["id", "invited_by", "expires_at", "accepted_at", "created_at"]

    def validate_email(self, value):
        return value.strip().lower()
