from decimal import Decimal
from rest_framework import serializers
from .models import Payment, PaymentEvent, Refund


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict) and set(data) - set(self.fields):
            raise serializers.ValidationError({'non_field_errors': ['Unsupported fields. Do not submit card data.']})
        return super().to_internal_value(data)


class PaymentCreateSerializer(StrictSerializer):
    appointment = serializers.IntegerField(min_value=1, required=False)
    order = serializers.UUIDField(required=False)
    method = serializers.ChoiceField(choices=Payment.Method.choices, default=Payment.Method.ON_SITE)


    def validate(self, attrs):
        if ("appointment" in attrs) == ("order" in attrs):
            raise serializers.ValidationError("Specify exactly one appointment or order.")
        return attrs


class RefundRequestSerializer(StrictSerializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))


class WebhookSerializer(StrictSerializer):
    event_id = serializers.CharField(max_length=150)
    payment_id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=[Payment.Status.PAID, Payment.Status.FAILED, Payment.Status.CANCELLED])
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    currency = serializers.CharField(max_length=3)


class PaymentEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentEvent
        fields = ['id', 'from_status', 'to_status', 'actor', 'created_at']
        read_only_fields = fields


class RefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = ['id', 'amount', 'created_at']
        read_only_fields = fields


class PaymentSerializer(serializers.ModelSerializer):
    history = PaymentEventSerializer(many=True, read_only=True)
    refunds = RefundSerializer(many=True, read_only=True)

    class Meta:
        model = Payment
        fields = ['id', 'appointment', 'order', 'amount', 'currency', 'status', 'method',
                  'provider', 'provider_reference', 'created_at', 'paid_at', 'history', 'refunds']
        read_only_fields = fields


class WebhookResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=Payment.Status.choices)
