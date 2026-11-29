from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient
from apps.clinics.models import Clinic
from apps.users.models import CustomUser
from .models import Product, StockItem, Order


@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks.')
class LastStockRaceTests(TransactionTestCase):
    def test_last_unit_has_one_winner(self):
        owner = CustomUser.objects.create(email='race@stock.test')
        clinic = Clinic.objects.create(name='Stock', email='race@stock.clinic')
        product = Product.objects.create(clinic=clinic, name='Last item', sku='LAST', price=100)
        stock = StockItem.objects.create(product=product, quantity=1)
        barrier = Barrier(2)

        def buy(_):
            try:
                client = APIClient()
                client.force_authenticate(owner)
                barrier.wait(timeout=10)
                return client.post('/api/orders/', {'clinic': clinic.pk,
                    'items': [{'product': product.pk, 'quantity': 1}]}, format='json').status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(buy, range(2)))
        self.assertEqual(statuses, [201, 409])
        self.assertEqual(Order.objects.count(), 1)
        stock.refresh_from_db()
        self.assertEqual(stock.quantity, 0)
