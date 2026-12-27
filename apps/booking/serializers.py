from datetime import datetime
from apps.core.contracts import TransportSummary
from apps.clinics.drivers import available_drivers, DriverOptionSerializer, TripDriverSerializer
from drf_spectacular.utils import extend_schema_field
from .availability import ensure_slot_available
from apps.core.exceptions import SlotConflict
from datetime import timedelta
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers
from apps.clinics.models import Clinic
from apps.clinics.access import has_clinic_role, CLINIC_MANAGERS
from apps.clinics.models import ClinicMembership
from .models import Service, Appointment, TransportRequest, TransportStatusEvent


class ServiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Service
        fields = ["id", "clinic", "name", "description", "duration_minutes", "price", "is_active"]
        read_only_fields = ["id"]

    def validate_duration_minutes(self, value):
        if value < 1:
            raise serializers.ValidationError("Duration must be at least one minute.")
        return value

    def validate(self, attrs):
        if self.instance and "clinic" in attrs and attrs["clinic"] != self.instance.clinic:
            raise serializers.ValidationError("Cannot move a service to another clinic.")
        if self.instance and "duration_minutes" in attrs:
            new_duration = attrs["duration_minutes"]
            if new_duration != self.instance.duration_minutes and Appointment.objects.filter(
                service=self.instance, status=Appointment.Status.BOOKED,
                starts_at__gt=timezone.now(),
            ).exists():
                raise serializers.ValidationError("Cannot change duration while active bookings exist.")
        return attrs


def check_driver(appointment, details):
    # Called under the appointment/clinic lock for both ways to request a trip.
    driver_id = details.get("assigned_driver_id")
    if driver_id is None:  # Legacy clients send unassigned requests for clinic review.
        return
    drivers = available_drivers(appointment.clinic_id, appointment.owner_id)
    if not drivers.select_for_update().filter(user_id=driver_id).exists():
        raise serializers.ValidationError({"driver_id": "Choose an available driver for this clinic."})


class TransportInputSerializer(serializers.Serializer):
    driver_id = serializers.IntegerField(source="assigned_driver_id", min_value=1, max_value=9223372036854775807, required=False)
    pickup_latitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90, required=False, allow_null=True)
    pickup_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180, required=False, allow_null=True)
    return_latitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90, required=False, allow_null=True)
    return_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180, required=False, allow_null=True)

    pickup_address = serializers.CharField(max_length=255, error_messages={
        "required": "Pickup address is required.", "blank": "Pickup address is required.",
    })
    return_address = serializers.CharField(max_length=255, required=False)
    contact_phone = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    handling_notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        attrs.setdefault("return_address", attrs["pickup_address"])
        return attrs


class AppointmentSerializer(serializers.ModelSerializer):
    transport = TransportInputSerializer(required=False, write_only=True)
    pet_name = serializers.CharField(source="pet.name", read_only=True)
    service_name = serializers.CharField(source="service.name", read_only=True)
    service_duration_minutes = serializers.IntegerField(source="service.duration_minutes", read_only=True)
    clinic_name = serializers.CharField(source="clinic.name", read_only=True)
    clinic_address = serializers.CharField(source="clinic.address", read_only=True)
    ends_at = serializers.SerializerMethodField()
    payment_status = serializers.CharField(read_only=True)

    def get_ends_at(self, obj) -> datetime:
        return obj.starts_at + timedelta(minutes=obj.service.duration_minutes)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        transport = getattr(instance, "transport", None)
        data["transport"] = None if transport is None else {
            "id": transport.pk, "status": transport.status, "assigned_driver": transport.assigned_driver_id,
            "pickup_address": transport.pickup_address,
        }
        user = self.context["request"].user
        if user.is_superuser or instance.clinic_id in self.context.get("managed_clinics", ()):
            data["owner_name"] = f"{instance.owner.first_name} {instance.owner.last_name}".strip()
        return data

    class Meta:
        model = Appointment
        validators = []  # Slot conflicts are checked under the clinic lock and return 409.
        fields = ["id", "clinic", "owner", "pet", "service",
                  "starts_at", "status", "created_at", "payment_status", "transport",
                  "pet_name", "service_name", "service_duration_minutes", "clinic_name", "clinic_address", "ends_at"]
        read_only_fields = ["id", "owner", "status", "created_at", "payment_status"]

    def validate(self, attrs):
        clinic = attrs.get("clinic", getattr(self.instance, "clinic", None))
        pet = attrs.get("pet", getattr(self.instance, "pet", None))
        service = attrs.get("service", getattr(self.instance, "service", None))
        start = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        if not all([clinic, pet, service, start]):
            return attrs
        if not clinic.is_active or pet.owner_id != self.context["request"].user.pk:
            raise serializers.ValidationError("Clinic must be active and pet must belong to you.")
        if not service.is_active or service.clinic_id != clinic.pk:
            raise serializers.ValidationError("Service is not available in this clinic.")
        if start <= timezone.now():
            raise serializers.ValidationError({"starts_at": "Choose a future slot."})
        return attrs

    def create(self, validated_data):
        transport = validated_data.pop("transport", None)
        validated_data["owner"] = self.context["request"].user
        try:
            with transaction.atomic():
                clinic = Clinic.objects.select_for_update().get(pk=validated_data["clinic"].pk)
                ensure_slot_available(clinic, validated_data["service"], validated_data["starts_at"])
                validated_data["price_snapshot"] = Service.objects.get(pk=validated_data["service"].pk).price
                appointment = Appointment.objects.create(**validated_data)
                if transport is not None:
                    check_driver(appointment, transport)
                    TransportRequest.objects.create(appointment=appointment, **transport)
                return appointment
        except IntegrityError:
            raise SlotConflict()


class RescheduleSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()

    def validate_starts_at(self, value):
        if value <= timezone.now():
            raise serializers.ValidationError("Choose a future slot.")
        return value


class TransportEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = TransportStatusEvent
        fields = ["id", "from_status", "to_status", "actor", "note", "created_at"]
        read_only_fields = fields


class TransportAdvanceSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=TransportRequest.Status.choices)
    assigned_driver = serializers.IntegerField(min_value=1, required=False)
    staff_notes = serializers.CharField(required=False, allow_blank=True)
    rejection_reason = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs["status"] == TransportRequest.Status.REJECTED and not attrs.get("rejection_reason"):
            raise serializers.ValidationError({"rejection_reason": "Rejection reason is required."})
        return attrs


class TransportSerializer(serializers.ModelSerializer):
    appointment_status = serializers.CharField(source="appointment.status", read_only=True)
    clinic = serializers.IntegerField(source="appointment.clinic_id", read_only=True)
    driver_id = serializers.IntegerField(source="assigned_driver_id", min_value=1, max_value=9223372036854775807, write_only=True, required=False)
    driver = serializers.SerializerMethodField()

    @extend_schema_field(TripDriverSerializer(allow_null=True))
    def get_driver(self, trip):
        user = trip.assigned_driver
        if not user:
            return None
        if trip.driver_snapshot:
            data = trip.driver_snapshot.copy()
            if self.context["request"].user.pk not in (trip.appointment.owner_id, trip.assigned_driver_id):
                data.pop("phone", None)
                data.pop("license_plate", None)
            return data
        profile = getattr(user, "driver_profile", None)
        if profile:
            return DriverOptionSerializer(profile).data
        return {"id": user.pk, "first_name": user.first_name, "last_name": user.last_name}


    pet_name = serializers.CharField(source="appointment.pet.name", read_only=True)
    clinic_address = serializers.CharField(source="appointment.clinic.address", read_only=True)
    contact_phone = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    starts_at = serializers.DateTimeField(source="appointment.starts_at", read_only=True)

    pickup_latitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90, required=False, allow_null=True)
    pickup_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180, required=False, allow_null=True)
    return_latitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90, required=False, allow_null=True)
    return_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180, required=False, allow_null=True)

    history = TransportEventSerializer(many=True, read_only=True)
    pickup_address = serializers.CharField(max_length=255, error_messages={
        "required": "Pickup address is required.", "blank": "Pickup address is required.",
    })

    def validate(self, attrs):
        attrs.setdefault("return_address", attrs.get("pickup_address", ""))
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        user = self.context["request"].user
        if instance.appointment.owner_id != user.pk and not has_clinic_role(
            user, instance.appointment.clinic_id, CLINIC_MANAGERS
        ):
            for field in ("staff_notes", "rejection_reason"):
                data.pop(field, None)
            for event in data["history"]:
                event.pop("note", None)
                event.pop("actor", None)
        return data

    class Meta:
        model = TransportRequest
        fields = [
            "id", "appointment", "appointment_status", "clinic", "pet_name", "starts_at", "clinic_address", "pickup_address", "contact_phone",
            "handling_notes", "status", "assigned_driver", "driver_id", "driver", "updated_at",
            "return_address", "staff_notes", "rejection_reason", "history",
            "pickup_latitude", "pickup_longitude", "return_latitude", "return_longitude",
        ]
        read_only_fields = ["id", "status", "assigned_driver", "updated_at", "staff_notes", "rejection_reason", "history"]

    def validate_appointment(self, appointment):
        if appointment.owner_id != self.context["request"].user.pk:
            raise serializers.ValidationError("Appointment is not yours.")
        if appointment.status != Appointment.Status.BOOKED:
            raise serializers.ValidationError("Appointment is not active.")
        if appointment.starts_at <= timezone.now():
            raise serializers.ValidationError("Pickup requires a future appointment.")
        if hasattr(appointment, "transport"):
            raise serializers.ValidationError("Transport already requested.")
        return appointment

    def create(self, validated_data):
        try:
            with transaction.atomic():
                appointment = Appointment.objects.select_for_update().filter(
                    pk=validated_data["appointment"].pk
                ).first()
                if appointment is None or appointment.status != Appointment.Status.BOOKED:
                    raise serializers.ValidationError({"appointment": "Appointment is not active."})
                validated_data["appointment"] = appointment
                check_driver(validated_data["appointment"], validated_data)
                return TransportRequest.objects.create(**validated_data)
        except IntegrityError:
            raise serializers.ValidationError({"appointment": "Transport request already exists."})


class AppointmentResponseSerializer(AppointmentSerializer):
    transport = TransportSummary(read_only=True, allow_null=True)
    owner_name = serializers.CharField(read_only=True, required=False)

    class Meta(AppointmentSerializer.Meta):
        fields = AppointmentSerializer.Meta.fields + ["owner_name"]
