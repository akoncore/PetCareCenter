import hashlib
import hmac
from abc import ABC, abstractmethod
from django.conf import settings
from rest_framework.exceptions import APIException, PermissionDenied


class ProviderUnavailable(APIException):
    status_code = 503
    default_detail = 'Payment provider is not configured.'
    default_code = 'provider_unavailable'


class PaymentProvider(ABC):
    @abstractmethod
    def create_checkout(self, payment): ...

    @abstractmethod
    def verify_webhook(self, body, signature): ...

    @abstractmethod
    def refund(self, payment, refund): ...


class MockProvider(PaymentProvider):
    def create_checkout(self, payment):
        return {'provider_reference': str(payment.pk), 'checkout_url': None, 'demo': True}

    def verify_webhook(self, body, signature):
        secret = settings.PAYMENT_WEBHOOK_SECRET
        expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        if not secret or not hmac.compare_digest(expected, signature):
            raise PermissionDenied('Invalid webhook signature.')

    def refund(self, payment, refund):
        return str(refund.pk)


class HalykProvider(PaymentProvider):
    """Disabled scaffold: implement hosted checkout/status verification with merchant credentials."""
    def create_checkout(self, payment):
        raise ProviderUnavailable()

    def verify_webhook(self, body, signature):
        raise ProviderUnavailable()

    def refund(self, payment, refund):
        raise ProviderUnavailable()


def get_provider(name):
    if name == 'mock':
        return MockProvider()
    if name == 'halyk':
        return HalykProvider()
    raise ProviderUnavailable()
