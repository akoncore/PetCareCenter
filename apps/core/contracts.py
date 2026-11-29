from rest_framework import serializers
from apps.booking.statuses import AppointmentStatus, TransportStatus, OnSitePaymentStatus


class TransportSummary(serializers.Serializer):
    id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=TransportStatus.choices)
    assigned_driver = serializers.IntegerField(allow_null=True)
    pickup_address = serializers.CharField()


class MembershipSummary(serializers.Serializer):
    clinic = serializers.IntegerField()
    clinic_name = serializers.CharField()
    role = serializers.CharField()


class DriverSummary(serializers.Serializer):
    id = serializers.IntegerField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()


class CompleteRequest(serializers.Serializer):
    payment_status = serializers.ChoiceField(choices=OnSitePaymentStatus.choices, required=False)


class SlotQuery(serializers.Serializer):
    service = serializers.IntegerField(min_value=1)
    date = serializers.DateField()


class Slot(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    available = serializers.BooleanField()


class SlotResponse(serializers.Serializer):
    date = serializers.DateField()
    timezone = serializers.CharField()
    slots = Slot(many=True)


class OverviewAppointment(serializers.Serializer):
    id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=AppointmentStatus.choices)
    starts_at = serializers.DateTimeField()
    pet_name = serializers.CharField()
    service_name = serializers.CharField()
    owner_name = serializers.CharField()
    transport = TransportSummary(allow_null=True)


class OverviewResponse(serializers.Serializer):
    clinic = serializers.IntegerField()
    counters = serializers.DictField(child=serializers.IntegerField())
    appointments = OverviewAppointment(many=True)
    transport_queue = TransportSummary(many=True)


class DashboardResponse(serializers.Serializer):
    clinic = serializers.IntegerField()
    active_services = serializers.IntegerField()
    upcoming_appointments = serializers.IntegerField()
    pending_transport = serializers.IntegerField()
    next_appointments = serializers.ListField(child=serializers.DictField())


class ReminderQuery(serializers.Serializer):
    hours = serializers.IntegerField(min_value=1, max_value=8760, default=72)


class ReminderResponse(serializers.Serializer):
    type = serializers.ChoiceField(choices=['appointment', 'pickup'])
    appointment = serializers.IntegerField()
    starts_at = serializers.DateTimeField()
    pet_name = serializers.CharField()
    service_name = serializers.CharField()
    pickup_address = serializers.CharField(allow_null=True)
    driver_name = serializers.CharField(allow_null=True)
    transport_status = serializers.ChoiceField(choices=TransportStatus.choices, allow_null=True)


class LoginRequest(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)


class InvitationAcceptRequest(serializers.Serializer):
    token = serializers.CharField()


class InvitationAcceptResponse(serializers.Serializer):
    clinic = serializers.IntegerField()
    role = serializers.CharField()
