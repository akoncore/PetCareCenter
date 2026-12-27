from apps.tracking.services import location, eta, LocationThrottle
from apps.tracking.serializers import LocationSerializer, EtaSerializer
from drf_spectacular.utils import extend_schema, extend_schema_view
from apps.core.contracts import CompleteRequest
from .serializers import AppointmentResponseSerializer
from .filters import AppointmentQuery, TransportQuery
from .filters import filter_bookings
from apps.core.pagination import ApiPagination
from apps.core.exceptions import SlotConflict
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from apps.clinics.models import ClinicMembership
from apps.clinics.drivers import TripDriverSerializer
from apps.clinics.access import CLINIC_MANAGERS, has_clinic_role, managed_clinic_ids
from apps.clinics.models import Clinic
from .models import Service, Appointment, TransportRequest, TransportStatusEvent
from .statuses import TRANSPORT_TRANSITIONS, OnSitePaymentStatus
from .access import visible_appointments, visible_transport
from .serializers import (
    ServiceSerializer, AppointmentSerializer, RescheduleSerializer,
    TransportSerializer, TransportAdvanceSerializer, ensure_slot_available,
)


class ServiceViewSet(viewsets.ModelViewSet):
    pagination_class = ApiPagination
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = ServiceSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = Service.objects.select_related("clinic")
        user = self.request.user
        if user.is_superuser:
            return qs
        admin_clinics = managed_clinic_ids(user, [ClinicMembership.Role.ADMIN])
        return qs.filter(Q(is_active=True, clinic__is_active=True)
                         | Q(clinic_id__in=admin_clinics)).distinct()

    def perform_create(self, serializer):
        clinic = serializer.validated_data["clinic"]
        if not has_clinic_role(self.request.user, clinic.pk, [ClinicMembership.Role.ADMIN]):
            raise PermissionDenied("Only clinic administrators may add services.")
        if not clinic.is_active:
            raise ValidationError("Clinic is inactive.")
        serializer.save()

    def perform_update(self, serializer):
        obj = self.get_object()
        if not has_clinic_role(self.request.user, obj.clinic_id, [ClinicMembership.Role.ADMIN]):
            raise PermissionDenied("Clinic administrator role required.")
        serializer.save()

    def perform_destroy(self, instance):
        if not has_clinic_role(self.request.user, instance.clinic_id, [ClinicMembership.Role.ADMIN]):
            raise PermissionDenied("Clinic administrator role required.")
        # Keep bookings and historical records intact.
        instance.is_active = False
        instance.save(update_fields=["is_active"])


@extend_schema_view(
    list=extend_schema(parameters=[AppointmentQuery], responses=AppointmentResponseSerializer(many=True)),
    retrieve=extend_schema(responses=AppointmentResponseSerializer),
    create=extend_schema(request=AppointmentSerializer, responses={201: AppointmentResponseSerializer}),
    reschedule=extend_schema(request=RescheduleSerializer, responses=AppointmentResponseSerializer),
    cancel=extend_schema(request=None, responses=AppointmentResponseSerializer),
    complete=extend_schema(request=CompleteRequest, responses=AppointmentResponseSerializer),
)
class AppointmentViewSet(viewsets.ModelViewSet):
    pagination_class = ApiPagination
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = AppointmentSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["managed_clinics"] = set(managed_clinic_ids(self.request.user))
        return context

    def get_queryset(self):
        return filter_bookings(visible_appointments(self.request.user), self.request.query_params)

    @action(detail=True, methods=["post"])
    def reschedule(self, request, pk=None):
        serializer = RescheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        start = serializer.validated_data["starts_at"]
        with transaction.atomic():
            item = self.get_object()
            # Clinic row serializes slot reservation and reschedule on PostgreSQL.
            Clinic.objects.select_for_update().get(pk=item.clinic_id)
            item = Appointment.objects.select_for_update().get(pk=item.pk)
            if item.owner_id != request.user.pk and not has_clinic_role(
                request.user, item.clinic_id, CLINIC_MANAGERS
            ):
                raise PermissionDenied("Only the owner or clinic staff may reschedule.")
            if item.status != Appointment.Status.BOOKED:
                raise ValidationError("Appointment is not active.")
            if hasattr(item, "transport") and item.transport.status not in [
                TransportRequest.Status.REQUESTED, TransportRequest.Status.REJECTED,
            ]:
                raise ValidationError("Confirmed transport must be rearranged by the clinic.")
            if not item.service.is_active:
                raise ValidationError("Service is unavailable.")
            ensure_slot_available(item.clinic, item.service, start, exclude_id=item.pk)
            item.starts_at = start
            try:
                item.save(update_fields=["starts_at"])
            except IntegrityError:
                raise SlotConflict()
        return Response(self.get_serializer(item).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        with transaction.atomic():
            item = self.get_object()
            Clinic.objects.select_for_update().get(pk=item.clinic_id)
            item = Appointment.objects.select_for_update().get(pk=item.pk)
            if item.owner_id != request.user.pk and not has_clinic_role(
                request.user, item.clinic_id, CLINIC_MANAGERS
            ):
                raise PermissionDenied("Owner or clinic staff required.")
            if item.status != Appointment.Status.BOOKED:
                raise ValidationError("Appointment is not active.")
            if hasattr(item, "transport") and item.transport.status not in [
                TransportRequest.Status.REQUESTED, TransportRequest.Status.REJECTED,
            ]:
                raise ValidationError("Confirmed transport must be cancelled by coordination.")
            if hasattr(item, "transport") and item.transport.status == TransportRequest.Status.REQUESTED:
                TransportStatusEvent.objects.create(
                    transport=item.transport, from_status=item.transport.status,
                    to_status=TransportRequest.Status.REJECTED, actor=request.user,
                    note="Appointment cancelled.",
                )
                item.transport.rejection_reason = "Appointment cancelled."
                item.transport.status = TransportRequest.Status.REJECTED
                item.transport.save(update_fields=["status", "updated_at", "rejection_reason"])
            from apps.payments.services import cancel_payment
            cancel_payment(item, request.user)
            item.status = Appointment.Status.CANCELLED
            item.save(update_fields=["status"])
        return Response(self.get_serializer(item).data)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        with transaction.atomic():
            item = self.get_object()
            item = Appointment.objects.select_for_update().get(pk=item.pk)
            if not has_clinic_role(request.user, item.clinic_id, CLINIC_MANAGERS):
                raise PermissionDenied("Clinic staff required.")
            if item.status != Appointment.Status.BOOKED:
                raise ValidationError("Appointment is not active.")
            payment_status = request.data.get("payment_status")
            if payment_status is not None and payment_status not in OnSitePaymentStatus.values:
                raise ValidationError({"payment_status": "Invalid payment status."})
            if payment_status == OnSitePaymentStatus.PAID:
                from apps.payments.models import Payment, PaymentEvent
                from apps.payments.services import mark_paid
                payment, created = Payment.objects.select_for_update().get_or_create(appointment=item, defaults={
                    "owner": item.owner, "amount": item.price_snapshot,
                    "idempotency_key": f"complete:{item.pk}",
                })
                if created:
                    PaymentEvent.objects.create(payment=payment, to_status=payment.status, actor=request.user)
                if payment.method != Payment.Method.ON_SITE:
                    raise ValidationError("Online payment cannot be marked paid on site.")
                mark_paid(payment, request.user)
            item.status = Appointment.Status.COMPLETED
            item.save(update_fields=["status"])
        return Response(self.get_serializer(item).data)


@extend_schema_view(
    list=extend_schema(parameters=[TransportQuery]),
    advance=extend_schema(request=TransportAdvanceSerializer, responses=TransportSerializer),
)
class TransportViewSet(viewsets.ModelViewSet):
    pagination_class = ApiPagination
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = TransportSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        return filter_bookings(visible_transport(self.request.user), self.request.query_params, transport=True)

    @extend_schema(methods=["GET"], responses=LocationSerializer)
    @extend_schema(methods=["POST"], request=LocationSerializer, responses={201: LocationSerializer})
    @action(detail=True, methods=["get", "post"], throttle_classes=[LocationThrottle])
    def location(self, request, pk=None):
        return location(request, pk)

    @extend_schema(responses=EtaSerializer)
    @action(detail=True, methods=["get"])
    def eta(self, request, pk=None):
        return eta(request, pk)

    @action(detail=True, methods=["post"])
    def advance(self, request, pk=None):
        serializer = TransportAdvanceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            item = self.get_object()
            item = TransportRequest.objects.select_for_update().select_related(
                "appointment__clinic"
            ).get(pk=item.pk)
            clinic = item.appointment.clinic
            admin = has_clinic_role(request.user, clinic.pk, [ClinicMembership.Role.ADMIN])
            staff = has_clinic_role(request.user, clinic.pk, [ClinicMembership.Role.STAFF])
            driver = (item.assigned_driver_id == request.user.pk and
                      has_clinic_role(request.user, clinic.pk, [ClinicMembership.Role.TRANSPORT]))
            allowed = TRANSPORT_TRANSITIONS
            next_status = data["status"]
            if next_status not in allowed.get(item.status, ()):
                raise ValidationError({"status": "Invalid transport status transition."})
            if item.status == TransportRequest.Status.REQUESTED:
                if item.appointment.status != Appointment.Status.BOOKED:
                    raise ValidationError("Appointment is not active.")
                if item.assigned_driver_id:
                    if not driver:
                        raise PermissionDenied("Only the selected driver can answer this request.")
                    if data.get("assigned_driver", item.assigned_driver_id) != item.assigned_driver_id:
                        raise ValidationError({"assigned_driver": "Cannot change the selected driver."})
                elif not (admin or staff):
                    raise PermissionDenied("Clinic staff approval required.")
                if next_status == TransportRequest.Status.CONFIRMED:
                    driver_id = item.assigned_driver_id or data.get("assigned_driver")
                    if not driver_id or not ClinicMembership.objects.filter(
                        user_id=driver_id, user__is_active=True,
                        clinic=clinic, is_active=True,
                        role=ClinicMembership.Role.TRANSPORT,
                    ).exists():
                        raise ValidationError({"assigned_driver": "Choose an active clinic driver."})
                    item.assigned_driver_id = driver_id
                    # Later profile edits must not change an accepted trip's contact details.
                    profile = getattr(item.assigned_driver, "driver_profile", None)
                    if profile:
                        item.driver_snapshot = dict(TripDriverSerializer(profile).data)
            elif not (driver or admin):
                raise PermissionDenied("Assigned driver or clinic administrator required.")
            if item.appointment.status == Appointment.Status.CANCELLED:
                raise ValidationError("Transport cannot proceed for a cancelled appointment.")
            previous_status = item.status
            if "staff_notes" in data:
                if not (admin or staff):
                    raise PermissionDenied("Only clinic personnel may edit staff notes.")
                item.staff_notes = data["staff_notes"]
            if next_status == TransportRequest.Status.REJECTED:
                item.rejection_reason = data["rejection_reason"]
            item.status = next_status
            item.save()
            TransportStatusEvent.objects.create(
                transport=item, from_status=previous_status, to_status=next_status,
                actor=request.user, note=data.get("rejection_reason") or data.get("staff_notes", ""),
            )
        return Response(self.get_serializer(item).data)
