from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.generics import get_object_or_404
from apps.booking.models import Appointment
from apps.clinics.models import Clinic
from apps.pets.models import Pet
from .models import Product, StockItem, Order, OrderItem, Prescription


class OutOfStock(APIException):
    status_code = 409
    default_code = 'out_of_stock'
    default_detail = 'Requested quantity is not available.'


@transaction.atomic
def create_order(owner, data):
    clinic = get_object_or_404(Clinic, pk=data['clinic'], is_active=True)
    pet = get_object_or_404(Pet, pk=data['pet'], owner=owner) if data.get('pet') else None
    appointment = get_object_or_404(Appointment, pk=data['appointment'], owner=owner, clinic=clinic) if data.get('appointment') else None
    if appointment and pet and appointment.pet_id != pet.pk:
        raise ValidationError('Appointment and pet must match.')
    ids = [row['product'] for row in data['items']]
    products = {p.pk: p for p in Product.objects.select_for_update().filter(pk__in=ids, clinic=clinic, is_active=True).order_by('pk')}
    if len(products) != len(ids):
        raise ValidationError('Products must be active and belong to the order clinic.')
    stocks = {s.product_id: s for s in StockItem.objects.select_for_update().filter(product_id__in=ids).order_by('product_id')}
    total = Decimal('0')
    for row in data['items']:
        product = products[row['product']]
        if product.requires_prescription and (pet is None or not Prescription.objects.filter(
            pet=pet, product=product, clinic=clinic, expires_at__gt=timezone.now(),
        ).exists()):
            raise ValidationError('A valid prescription for this pet and product is required.')
        stock = stocks.get(product.pk)
        if stock is None or stock.quantity < row['quantity']:
            raise OutOfStock()
        stock.quantity -= row['quantity']
        stock.save(update_fields=['quantity'])
        total += product.price * row['quantity']
    order = Order.objects.create(owner=owner, clinic=clinic, pet=pet, appointment=appointment, total_amount=total)
    OrderItem.objects.bulk_create([OrderItem(order=order, product=products[row['product']], quantity=row['quantity'],
                                            unit_price=products[row['product']].price) for row in data['items']])
    return order


def cancel_order(order, actor):
    if order.status == Order.Status.CANCELLED:
        return
    if order.status == Order.Status.PICKED_UP:
        raise ValidationError('Picked-up orders cannot be cancelled.')
    items = list(order.items.order_by('product_id'))
    list(Product.objects.select_for_update().filter(pk__in=[i.product_id for i in items]).order_by('pk'))
    stocks = {s.product_id: s for s in StockItem.objects.select_for_update().filter(product_id__in=[i.product_id for i in items]).order_by('product_id')}
    for item in items:
        stock = stocks.get(item.product_id)
        if stock is None:
            stock = StockItem.objects.create(product_id=item.product_id)
        stock.quantity += item.quantity
        stock.save(update_fields=['quantity'])
    from apps.payments.services import cancel_order_payment
    cancel_order_payment(order, actor)
    order.status = Order.Status.CANCELLED
    order.save(update_fields=['status'])
