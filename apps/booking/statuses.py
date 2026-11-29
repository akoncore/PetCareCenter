"""Canonical appointment and transport states and permitted journey transitions."""
from django.db import models


class AppointmentStatus(models.TextChoices):
    BOOKED = "booked", "Booked"
    CANCELLED = "cancelled", "Cancelled"
    COMPLETED = "completed", "Completed"


class TransportStatus(models.TextChoices):
    REQUESTED = "requested", "Requested"
    CONFIRMED = "confirmed", "Confirmed"
    REJECTED = "rejected", "Rejected"
    PICKED_UP = "picked_up", "Picked up"
    AT_CLINIC = "at_clinic", "At clinic"
    RETURNED = "returned", "Returned"


TRANSPORT_TRANSITIONS = {
    TransportStatus.REQUESTED: (TransportStatus.CONFIRMED, TransportStatus.REJECTED),
    TransportStatus.CONFIRMED: (TransportStatus.PICKED_UP,),
    TransportStatus.PICKED_UP: (TransportStatus.AT_CLINIC,),
    TransportStatus.AT_CLINIC: (TransportStatus.RETURNED,),
}


class OnSitePaymentStatus(models.TextChoices):
    PENDING = "pending_on_site", "Pending On-Site Payment"
    PAID = "paid_on_site", "Paid On-Site"
