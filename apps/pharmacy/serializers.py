from decimal import Decimal
from django.utils import timezone
from rest_framework import serializers
from .models import ProductCategory, Product, StockItem, Order, OrderItem, Prescription


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCategory
        fields = ['id', 'clinic', 'name']
        read_only_fields = ['id']

    def validate(self, attrs):
        if self.instance and attrs.get('clinic', self.instance.clinic) != self.instance.clinic:
            raise serializers.ValidationError('Cannot move categories between clinics.')
        return attrs


class ProductSerializer(serializers.ModelSerializer):
    quantity = serializers.IntegerField(source='stock.quantity', read_only=True, default=0)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0'))

    class Meta:
        model = Product
        fields = ['id', 'clinic', 'category', 'name', 'description', 'sku', 'price', 'requires_prescription', 'is_active', 'quantity']
        read_only_fields = ['id', 'quantity']

    def validate(self, attrs):
        clinic = attrs.get('clinic', getattr(self.instance, 'clinic', None))
        category = attrs.get('category', getattr(self.instance, 'category', None))
        if self.instance and clinic != self.instance.clinic:
            raise serializers.ValidationError('Cannot move products between clinics.')
        if category and category.clinic_id != clinic.pk:
            raise serializers.ValidationError('Category must belong to the product clinic.')
        return attrs


class StockSerializer(serializers.ModelSerializer):
    quantity = serializers.IntegerField(min_value=0)

    class Meta:
        model = StockItem
        fields = ['id', 'product', 'quantity']
        read_only_fields = ['id']

    def validate(self, attrs):
        if self.instance and attrs.get('product', self.instance.product) != self.instance.product:
            raise serializers.ValidationError('Cannot move stock to another product.')
        return attrs


class OrderItemInput(serializers.Serializer):
    product = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=10000)


class OrderCreateSerializer(serializers.Serializer):
    clinic = serializers.IntegerField(min_value=1)
    pet = serializers.UUIDField(required=False)
    appointment = serializers.IntegerField(min_value=1, required=False)
    items = OrderItemInput(many=True, allow_empty=False)

    def validate_items(self, value):
        ids = [row['product'] for row in value]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError('Use one line per product.')
        return value


class OrderItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)

    class Meta:
        model = OrderItem
        fields = ['product', 'product_name', 'quantity', 'unit_price']


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)

    class Meta:
        model = Order
        fields = ['id', 'owner', 'clinic', 'pet', 'appointment', 'status', 'total_amount', 'created_at', 'items']
        read_only_fields = fields


class PrescriptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Prescription
        fields = ['id', 'clinic', 'pet', 'product', 'note', 'issued_by', 'expires_at', 'created_at']
        read_only_fields = ['id', 'issued_by', 'created_at']

    def validate(self, attrs):
        if attrs['pet'].clinic_id != attrs['clinic'].pk:
            raise serializers.ValidationError('Pet must belong to this clinic.')
        if attrs.get('product') and attrs['product'].clinic_id != attrs['clinic'].pk:
            raise serializers.ValidationError('Product must belong to this clinic.')
        if not attrs.get('product') and not attrs.get('note'):
            raise serializers.ValidationError('Specify a product or staff-authored note.')
        if attrs['expires_at'] <= timezone.now():
            raise serializers.ValidationError('Prescription expiration must be in the future.')
        return attrs
