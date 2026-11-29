from decimal import Decimal
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError
from .models import Payment, PaymentEvent, Refund
from .providers import get_provider


class PaymentConflict(APIException):
    status_code = 409
    default_code = 'payment_conflict'
    default_detail = 'Payment already exists or idempotency key has a different request.'


def transition(payment, status, actor=None, event_key=None):
    previous = payment.status
    payment.status = status
    if status == Payment.Status.PAID and previous != Payment.Status.PAID:
        payment.paid_at = timezone.now()
    payment.save(update_fields=['status', 'paid_at'])
    PaymentEvent.objects.create(payment=payment, from_status=previous, to_status=status,
                                actor=actor, event_key=event_key)


def create_payment(target, owner, key, method):
    from apps.users.models import CustomUser
    from apps.booking.models import Appointment
    from apps.pharmacy.models import Order
    is_appointment = isinstance(target, Appointment)
    target_field = "appointment" if is_appointment else "order"
    with transaction.atomic():
        CustomUser.objects.select_for_update().get(pk=owner.pk)
        target = type(target).objects.select_for_update().get(pk=target.pk)
        existing = Payment.objects.filter(owner=owner, idempotency_key=key).first()
        if existing:
            if getattr(existing, target_field + "_id") != target.pk or existing.method != method:
                raise PaymentConflict()
            return existing, False
        if (is_appointment and target.status != Appointment.Status.BOOKED
            or not is_appointment and target.status == Order.Status.CANCELLED):
            raise ValidationError("Payment target is not active.")
        target_args = {target_field: target}
        if Payment.objects.filter(**target_args).exists():
            raise PaymentConflict()
        payment = Payment.objects.create(**target_args, owner=owner,
            amount=target.price_snapshot if is_appointment else target.total_amount,
            method=method, provider=settings.PAYMENT_PROVIDER, idempotency_key=key)
        if method == Payment.Method.ONLINE:
            checkout = get_provider(payment.provider).create_checkout(payment)
            payment.provider_reference = checkout['provider_reference']
            payment.save(update_fields=['provider_reference'])
        PaymentEvent.objects.create(payment=payment, to_status=payment.status, actor=owner)
        return payment, True


def mark_paid(payment, actor):
    if payment.status == Payment.Status.PAID:
        return
    if payment.status != Payment.Status.PENDING:
        raise ValidationError('Only pending payments can be paid.')
    transition(payment, Payment.Status.PAID, actor)


def refund_payment(payment, amount, actor):
    refunded = payment.refunds.aggregate(total=Sum('amount'))['total'] or Decimal('0')
    if payment.status != Payment.Status.PAID or amount <= 0 or amount > payment.amount - refunded:
        raise ValidationError({'amount': 'Refund must not exceed the remaining paid amount.'})
    refund = Refund.objects.create(payment=payment, amount=amount, actor=actor)
    if payment.method == Payment.Method.ONLINE:
        refund.provider_reference = get_provider(payment.provider).refund(payment, refund)
        refund.save(update_fields=['provider_reference'])
    transition(payment, Payment.Status.REFUNDED if refunded + amount == payment.amount else Payment.Status.PAID, actor)
    return refund


def cancel_target_payment(actor, **target):
    payment = Payment.objects.select_for_update().filter(**target).first()
    if payment is None:
        return
    if payment.status == Payment.Status.PAID:
        refunded = payment.refunds.aggregate(total=Sum('amount'))['total'] or Decimal('0')
        remaining = payment.amount - refunded
        if remaining:
            refund_payment(payment, remaining, actor)
        else:
            transition(payment, Payment.Status.REFUNDED, actor)
    elif payment.status == Payment.Status.PENDING:
        transition(payment, Payment.Status.CANCELLED, actor)


def cancel_payment(appointment, actor):
    cancel_target_payment(actor, appointment=appointment)


def cancel_order_payment(order, actor):
    cancel_target_payment(actor, order=order)
