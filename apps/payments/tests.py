import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from apps.booking.models import Appointment, Service
from apps.clinics.models import Clinic, ClinicMembership
from apps.pets.models import Pet
from apps.users.models import CustomUser
from .models import Payment, PaymentEvent


@override_settings(PAYMENT_WEBHOOK_SECRET='test-only-signing-key')
class PaymentTests(TestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create(email='owner@payments.test')
        self.other = CustomUser.objects.create(email='other@payments.test')
        self.admin = CustomUser.objects.create(email='admin@payments.test')
        self.staff = CustomUser.objects.create(email='staff@payments.test')
        self.clinic = Clinic.objects.create(name='Payments', email='payments@clinic.test')
        for user, role in [(self.admin, ClinicMembership.Role.ADMIN), (self.staff, ClinicMembership.Role.STAFF)]:
            ClinicMembership.objects.create(user=user, clinic=self.clinic, role=role)
        self.pet = Pet.objects.create(owner=self.owner, name='Luna', species='cat')
        self.service = Service.objects.create(clinic=self.clinic, name='Exam', price=Decimal('100'))
        self.appointment = Appointment.objects.create(owner=self.owner, clinic=self.clinic, pet=self.pet,
            service=self.service, starts_at=timezone.now()+timedelta(days=2), price_snapshot=Decimal('100'))
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def create(self, method=Payment.Method.ON_SITE, key='test-key'):
        response = self.client.post('/api/payments/', {'appointment': self.appointment.pk, 'method': method},
                                    HTTP_IDEMPOTENCY_KEY=key)
        self.assertIn(response.status_code, [200, 201], response.data)
        return response

    def webhook(self, payment, event='event-1', status=Payment.Status.PAID, amount='100.00', signature=None):
        body = json.dumps({'event_id': event, 'payment_id': str(payment.pk), 'status': status,
                           'amount': amount, 'currency': 'KZT'})
        signed = hmac.new(b'test-only-signing-key', body.encode(), hashlib.sha256).hexdigest()
        return self.client.post('/api/payments/webhook/mock/', body, content_type='application/json',
                                HTTP_X_PAYMENT_SIGNATURE=signature or signed, HTTP_AUTHORIZATION='Token invalid')

    def test_idempotency_snapshot_and_owner_isolation(self):
        first = self.create()
        self.assertEqual(self.create().data['id'], first.data['id'])
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(self.client.post('/api/payments/', {'appointment': self.appointment.pk}).status_code, 400)
        self.assertEqual(self.client.post('/api/payments/', {'appointment': self.appointment.pk, 'card_number': 'not-a-card'}, HTTP_IDEMPOTENCY_KEY='x').status_code, 400)
        self.assertEqual(self.client.post('/api/payments/', {'appointment': self.appointment.pk, 'method': Payment.Method.ONLINE}, HTTP_IDEMPOTENCY_KEY='test-key').status_code, 409)
        self.assertEqual(self.client.post('/api/payments/', {'appointment': self.appointment.pk}, HTTP_IDEMPOTENCY_KEY='different').status_code, 409)
        self.service.price = Decimal('999')
        self.service.save()
        self.assertEqual(self.create().data['amount'], '100.00')
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get('/api/payments/').data['count'], 0)
        self.assertEqual(self.client.get(f"/api/payments/{first.data['id']}/").status_code, 403)
        self.assertEqual(self.client.post('/api/payments/', {'appointment': self.appointment.pk}, HTTP_IDEMPOTENCY_KEY='foreign').status_code, 403)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.get('/api/payments/').data['count'], 1)

    def test_on_site_payment_refund_limits_and_roles(self):
        payment = self.create().data
        url = f"/api/payments/{payment['id']}/"
        self.assertEqual(self.client.post(url+'mark-paid/').status_code, 403)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post(url+'mark-paid/').status_code, 200)
        self.assertEqual(self.client.post(url+'mark-paid/').status_code, 200)
        self.assertEqual(self.client.post(url+'refund/', {'amount': '10'}).status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(url+'refund/', {'amount': '101'}).status_code, 400)
        self.assertEqual(self.client.post(url+'refund/', {'amount': '25'}).status_code, 200)
        self.assertEqual(self.client.post(url+'refund/', {'amount': '76'}).status_code, 400)
        self.assertEqual(self.client.post(url+'refund/', {'amount': '75'}).status_code, 200)
        self.assertEqual(self.client.post(url+'mark-paid/').status_code, 400)
        self.assertEqual(self.client.get(url).data['status'], Payment.Status.REFUNDED)

    def test_signed_webhook_idempotency_and_online_refund(self):
        payment = Payment.objects.get(pk=self.create(Payment.Method.ONLINE).data['id'])
        self.assertEqual(self.webhook(payment, signature='forged').status_code, 403)
        self.assertEqual(self.webhook(payment, amount='99').status_code, 400)
        self.assertEqual(self.webhook(payment).status_code, 200)
        self.assertEqual(self.webhook(payment).status_code, 200)
        self.assertEqual(payment.history.count(), 2)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post(f'/api/payments/{payment.pk}/mark-paid/').status_code, 400)
        self.assertEqual(self.client.post(f'/api/payments/{payment.pk}/refund/', {'amount': '100'}).status_code, 200)
        self.assertEqual(self.webhook(payment).status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REFUNDED)

    def test_cancel_refunds_paid_payment_and_cancels_pending(self):
        payment = Payment.objects.get(pk=self.create().data['id'])
        self.client.force_authenticate(self.admin)
        self.client.post(f'/api/payments/{payment.pk}/mark-paid/')
        self.client.force_authenticate(self.owner)
        response = self.client.post(f'/api/appointments/{self.appointment.pk}/cancel/')
        self.assertEqual(response.status_code, 200, response.data)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REFUNDED)
        self.assertEqual(payment.refunds.get().amount, Decimal('100'))

    def test_pending_cancel_and_inactive_appointment_payment(self):
        payment = Payment.objects.get(pk=self.create().data['id'])
        self.assertEqual(self.client.post(f'/api/appointments/{self.appointment.pk}/cancel/').status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.CANCELLED)
        payment.delete()
        self.assertEqual(self.client.post('/api/payments/', {'appointment': self.appointment.pk}, HTTP_IDEMPOTENCY_KEY='inactive').status_code, 400)

    def test_provider_scaffold_fails_closed(self):
        from .providers import get_provider, ProviderUnavailable
        for method, args in [('create_checkout', (None,)), ('verify_webhook', (b'', '')), ('refund', (None, None))]:
            with self.assertRaises(ProviderUnavailable):
                getattr(get_provider('halyk'), method)(*args)
        with self.assertRaises(ProviderUnavailable):
            get_provider('unknown')
