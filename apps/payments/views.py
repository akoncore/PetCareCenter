from apps.pharmacy.models import Order
from django.db import transaction
from django.db.models import Q
from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiParameter
from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.booking.models import Appointment
from apps.clinics.access import CLINIC_MANAGERS, has_clinic_role, managed_clinic_ids
from apps.clinics.models import ClinicMembership
from apps.core.pagination import ApiPagination
from .models import Payment, PaymentEvent
from .providers import get_provider
from .serializers import PaymentSerializer, PaymentCreateSerializer, RefundRequestSerializer, RefundSerializer, WebhookSerializer, WebhookResponseSerializer
from .services import create_payment, mark_paid, refund_payment, transition


@extend_schema_view(create=extend_schema(request=PaymentCreateSerializer, description="Supply exactly one appointment or order.", parameters=[OpenApiParameter("Idempotency-Key", type=str, location=OpenApiParameter.HEADER, required=True)], responses={201: PaymentSerializer, 200: PaymentSerializer}))
class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer
    pagination_class = ApiPagination
    queryset = Payment.objects.all()

    def get_queryset(self):
        qs = Payment.objects.select_related('appointment', 'order').prefetch_related('history', 'refunds')
        user = self.request.user
        if getattr(self, 'swagger_fake_view', False):
            return qs.none()
        if user.is_superuser:
            return qs
        return qs.filter(Q(owner=user) | Q(appointment__clinic_id__in=managed_clinic_ids(user)) | Q(order__clinic_id__in=managed_clinic_ids(user)))

    def get_object(self):
        item = get_object_or_404(Payment, pk=self.kwargs['pk'])
        if not self.get_queryset().filter(pk=item.pk).exists():
            raise PermissionDenied('You cannot access this payment.')
        return item

    def create(self, request):
        serializer = PaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = request.headers.get('Idempotency-Key', '').strip()
        if not key or len(key) > 128:
            raise ValidationError({'Idempotency-Key': 'Provide a key of 1 to 128 characters.'})
        data = serializer.validated_data
        appointment = (get_object_or_404(Appointment, pk=data['appointment']) if 'appointment' in data
                       else get_object_or_404(Order, pk=data['order']))
        if appointment.owner_id != request.user.pk:
            raise PermissionDenied('Only the owner may create this payment.')
        payment, created = create_payment(appointment, request.user, key, serializer.validated_data['method'])
        return Response(self.get_serializer(payment).data, status=201 if created else 200)

    @extend_schema(request=None, responses=PaymentSerializer)
    @action(detail=True, methods=['post'], url_path='mark-paid')
    def mark_paid(self, request, pk=None):
        item = self.get_object()
        with transaction.atomic():
            item = Payment.objects.select_for_update().get(pk=item.pk)
            if not has_clinic_role(request.user, item.clinic_id, CLINIC_MANAGERS):
                raise PermissionDenied('Clinic staff required.')
            if item.method != Payment.Method.ON_SITE:
                raise ValidationError('Online payments must be confirmed by the provider.')
            mark_paid(item, request.user)
        return Response(self.get_serializer(item).data)

    @extend_schema(request=RefundRequestSerializer, responses=RefundSerializer)
    @action(detail=True, methods=['post'])
    def refund(self, request, pk=None):
        item = self.get_object()
        serializer = RefundRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            item = Payment.objects.select_for_update().get(pk=item.pk)
            if not has_clinic_role(request.user, item.clinic_id, [ClinicMembership.Role.ADMIN]):
                raise PermissionDenied('Clinic administrator required.')
            refund = refund_payment(item, serializer.validated_data['amount'], request.user)
        return Response(RefundSerializer(refund).data)


class WebhookView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @extend_schema(request=WebhookSerializer, responses=WebhookResponseSerializer, parameters=[OpenApiParameter("X-Payment-Signature", type=str, location=OpenApiParameter.HEADER, required=True)])
    def post(self, request, provider):
        get_provider(provider).verify_webhook(request.body, request.headers.get('X-Payment-Signature', ''))
        serializer = WebhookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        event_key = f'{provider}:{data["event_id"]}'
        with transaction.atomic():
            payment = get_object_or_404(Payment.objects.select_for_update(), pk=data['payment_id'], provider=provider,
                                        method=Payment.Method.ONLINE)
            if payment.amount != data['amount'] or payment.currency != data['currency']:
                raise ValidationError('Webhook amount or currency does not match.')
            previous = PaymentEvent.objects.filter(event_key=event_key).first()
            if previous and previous.payment_id != payment.pk:
                raise ValidationError('Webhook event belongs to another payment.')
            if not previous and payment.status == Payment.Status.PENDING:
                transition(payment, data['status'], event_key=event_key)
        # Public acknowledgement contains no owner, appointment, or audit data.
        return Response({'id': payment.pk, 'status': payment.status})
