from django.conf import settings
from django.db import models
from django.db.models import Q
from .statuses import AppointmentStatus, TransportStatus, OnSitePaymentStatus


class Service(models.Model):
    clinic = models.ForeignKey("clinics.Clinic", on_delete=models.CASCADE, related_name="services")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Appointment(models.Model):
    Status = AppointmentStatus

    clinic = models.ForeignKey("clinics.Clinic", on_delete=models.PROTECT, related_name="appointments")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="appointments")
    pet = models.ForeignKey("pets.Pet", on_delete=models.PROTECT, related_name="appointments")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="appointments")
    starts_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.BOOKED)
    price_snapshot = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    @property
    def payment_status(self):
        from apps.payments.models import Payment
        payment = getattr(self, "payment", None)
        if payment is None:
            return OnSitePaymentStatus.PENDING
        if payment.method == Payment.Method.ON_SITE and payment.status in (Payment.Status.PENDING, Payment.Status.PAID):
            return OnSitePaymentStatus.PAID if payment.status == Payment.Status.PAID else OnSitePaymentStatus.PENDING
        return payment.status

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["clinic", "starts_at"], condition=Q(status=AppointmentStatus.BOOKED),
                                    name="unique_booked_clinic_start"),
        ]

    def __str__(self):
        return f"{self.pet} - {self.starts_at}"


class TransportRequest(models.Model):
    Status = TransportStatus

    appointment = models.OneToOneField(Appointment, on_delete=models.CASCADE, related_name="transport")
    pickup_address = models.CharField(max_length=255)
    return_address = models.CharField(max_length=255, blank=True)
    pickup_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    pickup_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    return_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    return_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    staff_notes = models.TextField(blank=True)
    rejection_reason = models.TextField(blank=True)
    contact_phone = models.CharField(max_length=40)
    handling_notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    driver_snapshot = models.JSONField(default=dict, blank=True, editable=False)
    assigned_driver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="transport_jobs")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Transport for appointment {self.appointment_id}"


class TransportStatusEvent(models.Model):
    transport = models.ForeignKey(TransportRequest, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=20, choices=TransportStatus.choices)
    to_status = models.CharField(max_length=20, choices=TransportStatus.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
