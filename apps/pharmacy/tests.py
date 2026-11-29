from datetime import timedelta
from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from apps.clinics.models import Clinic, ClinicMembership
from apps.pets.models import Pet
from apps.users.models import CustomUser
from apps.payments.models import Payment
from .models import Product, StockItem, Order, Prescription


class PharmacyTests(TestCase):
    def setUp(self):
        self.owner = CustomUser.objects.create(email='owner@shop.test')
        self.other = CustomUser.objects.create(email='other@shop.test')
        self.admin = CustomUser.objects.create(email='admin@shop.test')
        self.staff = CustomUser.objects.create(email='staff@shop.test')
        self.clinic = Clinic.objects.create(name='Shop', email='shop@clinic.test')
        self.other_clinic = Clinic.objects.create(name='Other', email='other@clinic.test')
        for user, role in [(self.admin, ClinicMembership.Role.ADMIN), (self.staff, ClinicMembership.Role.STAFF)]:
            ClinicMembership.objects.create(user=user, clinic=self.clinic, role=role)
        self.pet = Pet.objects.create(owner=self.owner, clinic=self.clinic, name='Luna', species='cat')
        self.product = Product.objects.create(clinic=self.clinic, name='Demo product', sku='DEMO', price=Decimal('100'))
        self.stock = StockItem.objects.create(product=self.product, quantity=2)
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def buy(self, **extra):
        return self.client.post('/api/orders/', {'clinic': self.clinic.pk, 'pet': str(self.pet.pk),
            'items': [{'product': self.product.pk, 'quantity': 1}], **extra}, format='json')

    def test_reservation_snapshot_out_of_stock_and_idempotent_cancel(self):
        first = self.buy()
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data['total_amount'], '100.00')
        self.product.price = Decimal('200')
        self.product.save()
        self.assertEqual(self.client.get(f"/api/orders/{first.data['id']}/").data['items'][0]['unit_price'], '100.00')
        self.assertEqual(self.buy().status_code, 201)
        response = self.buy()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data['code'], 'out_of_stock')
        url = f"/api/orders/{first.data['id']}/cancel/"
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 200)
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity, 1)

    def test_prescription_required_for_same_pet_product_and_clinic(self):
        self.product.requires_prescription = True
        self.product.save()
        self.assertEqual(self.buy().status_code, 400)
        payload = {'clinic': self.clinic.pk, 'pet': str(self.pet.pk), 'product': self.product.pk,
                   'expires_at': (timezone.now()+timedelta(days=2)).isoformat()}
        self.assertEqual(self.client.post('/api/prescriptions/', payload).status_code, 403)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post('/api/prescriptions/', payload).status_code, 201)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.buy().status_code, 201)
        Prescription.objects.update(expires_at=timezone.now()-timedelta(days=1))
        self.assertEqual(self.buy().status_code, 400)
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity, 1)

    def test_order_roles_and_full_fulfilment(self):
        order = self.buy().data
        url = f"/api/orders/{order['id']}/"
        self.assertEqual(self.client.post(url+'confirm/').status_code, 403)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get('/api/orders/').data['count'], 0)
        self.assertEqual(self.client.post(url+'cancel/').status_code, 404)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.post(url+'ready/').status_code, 400)
        for action in ['confirm', 'ready', 'pickup']:
            self.assertEqual(self.client.post(url+action+'/').status_code, 200)
        self.assertEqual(self.client.post(url+'cancel/').status_code, 400)

    def test_order_payment_and_cancellation_refund(self):
        order = self.buy().data
        response = self.client.post('/api/payments/', {'order': order['id']}, HTTP_IDEMPOTENCY_KEY='order-key')
        self.assertEqual(response.status_code, 201, response.data)
        payment_id = response.data['id']
        self.assertEqual(response.data['amount'], '100.00')
        self.assertEqual(self.client.post('/api/payments/', {'order': order['id']}, HTTP_IDEMPOTENCY_KEY='order-key').status_code, 200)
        self.client.force_authenticate(self.staff)
        self.assertEqual(self.client.get('/api/payments/').data['count'], 1)
        self.assertEqual(self.client.post(f'/api/payments/{payment_id}/mark-paid/').status_code, 200)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(f"/api/orders/{order['id']}/cancel/").status_code, 200)
        self.assertEqual(Payment.objects.get(pk=payment_id).status, Payment.Status.REFUNDED)
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity, 2)

    def test_catalog_and_stock_crud_require_admin(self):
        product_url = f'/api/products/{self.product.pk}/'
        self.assertEqual(self.client.get('/api/products/').status_code, 200)
        self.assertEqual(self.client.patch(product_url, {'price': '300'}).status_code, 403)
        self.assertEqual(self.client.delete(product_url).status_code, 403)
        self.assertEqual(self.client.get('/api/stock/').data['count'], 0)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.patch(product_url, {'price': '-1'}).status_code, 400)
        self.assertEqual(self.client.patch(product_url, {'price': '300'}).status_code, 200)
        self.assertEqual(self.client.patch(f'/api/stock/{self.stock.pk}/', {'quantity': -1}).status_code, 400)
        self.assertEqual(self.client.patch(f'/api/stock/{self.stock.pk}/', {'quantity': 5}).status_code, 200)
        self.assertEqual(self.client.delete(product_url).status_code, 204)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get('/api/products/').data['count'], 0)

    def test_invalid_order_inputs_and_unavailable_products(self):
        self.assertEqual(self.buy(items=[]).status_code, 400)
        self.assertEqual(self.buy(items=[{'product': self.product.pk, 'quantity': 0}]).status_code, 400)
        self.assertEqual(self.buy(items=[{'product': self.product.pk, 'quantity': 1}]*2).status_code, 400)
        self.assertEqual(self.buy(clinic=self.other_clinic.pk).status_code, 400)
        other_pet = Pet.objects.create(owner=self.other, name='Other', species='cat')
        self.assertEqual(self.buy(pet=str(other_pet.pk)).status_code, 404)
        self.assertEqual(self.client.post('/api/payments/', {}, HTTP_IDEMPOTENCY_KEY='missing').status_code, 400)
        self.stock.delete()
        self.assertEqual(self.buy().status_code, 409)

    def test_admin_catalog_creation_categories_and_stock_lifecycle(self):
        self.client.force_authenticate(self.admin)
        category = self.client.post('/api/product-categories/', {'clinic': self.clinic.pk, 'name': 'Care'})
        self.assertEqual(category.status_code, 201)
        category_url = f"/api/product-categories/{category.data['id']}/"
        self.assertEqual(self.client.patch(category_url, {'name': 'Supplies'}).status_code, 200)
        self.assertEqual(self.client.patch(category_url, {'clinic': self.other_clinic.pk}).status_code, 400)
        response = self.client.post('/api/products/', {'clinic': self.clinic.pk, 'category': category.data['id'],
                                                      'name': 'Supply', 'sku': 'SUPPLY', 'price': '20'})
        self.assertEqual(response.status_code, 201, response.data)
        product_id = response.data['id']
        stock = self.client.post('/api/stock/', {'product': product_id, 'quantity': 5})
        self.assertEqual(stock.status_code, 201)
        self.assertEqual(self.client.patch(f"/api/stock/{stock.data['id']}/", {'product': self.product.pk}).status_code, 400)
        self.assertEqual(self.client.delete(f"/api/stock/{stock.data['id']}/").status_code, 204)
        self.assertEqual(self.client.delete(category_url).status_code, 204)
        self.assertEqual(self.client.get('/api/products/', {'clinic': self.other_clinic.pk}).data['count'], 0)
        self.assertEqual(self.client.get('/api/products/', {'clinic': 'bad'}).status_code, 400)
        self.assertEqual(self.client.patch(f'/api/products/{product_id}/', {'clinic': self.other_clinic.pk}).status_code, 400)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post('/api/product-categories/', {'clinic': self.clinic.pk, 'name': 'Denied'}).status_code, 403)
        self.assertEqual(self.client.post('/api/products/', {'clinic': self.clinic.pk, 'name': 'Denied', 'sku': 'DENIED', 'price': 1}).status_code, 403)

    def test_prescription_validation_and_visibility(self):
        self.client.force_authenticate(self.staff)
        payload = {'clinic': self.clinic.pk, 'pet': str(self.pet.pk),
                   'expires_at': (timezone.now()+timedelta(days=1)).isoformat()}
        self.assertEqual(self.client.post('/api/prescriptions/', payload).status_code, 400)
        self.assertEqual(self.client.post('/api/prescriptions/', {**payload, 'note': 'Staff entry', 'clinic': self.other_clinic.pk}).status_code, 400)
        self.assertEqual(self.client.post('/api/prescriptions/', {**payload, 'note': 'Staff entry',
            'expires_at': (timezone.now()-timedelta(days=1)).isoformat()}).status_code, 400)
        self.assertEqual(self.client.post('/api/prescriptions/', {**payload, 'note': 'Staff entry'}).status_code, 201)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get('/api/prescriptions/').data['count'], 1)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get('/api/prescriptions/').data['count'], 0)
