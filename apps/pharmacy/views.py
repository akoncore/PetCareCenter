from django.db import transaction
from django.db.models import Q
from drf_spectacular.utils import extend_schema, extend_schema_view, OpenApiParameter
from rest_framework import viewsets, serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from apps.clinics.access import has_clinic_role, managed_clinic_ids, CLINIC_MANAGERS
from apps.clinics.models import ClinicMembership
from apps.core.pagination import ApiPagination
from .models import ProductCategory, Product, StockItem, Order, Prescription
from .serializers import CategorySerializer, ProductSerializer, StockSerializer, OrderCreateSerializer, OrderSerializer, PrescriptionSerializer
from .services import create_order, cancel_order


def require_admin(user, clinic_id):
    if not has_clinic_role(user, clinic_id, [ClinicMembership.Role.ADMIN]):
        raise PermissionDenied('Clinic administrator required.')


class CategoryViewSet(viewsets.ModelViewSet):
    serializer_class = CategorySerializer
    queryset = ProductCategory.objects.all()
    pagination_class = ApiPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        return ProductCategory.objects.filter(clinic__is_active=True)

    def perform_create(self, serializer):
        require_admin(self.request.user, serializer.validated_data['clinic'].pk)
        serializer.save()

    def perform_update(self, serializer):
        require_admin(self.request.user, serializer.instance.clinic_id)
        serializer.save()

    def perform_destroy(self, instance):
        require_admin(self.request.user, instance.clinic_id)
        instance.delete()


@extend_schema_view(list=extend_schema(parameters=[OpenApiParameter("clinic", type=int)]))
class ProductViewSet(viewsets.ModelViewSet):
    serializer_class = ProductSerializer
    queryset = Product.objects.all()
    pagination_class = ApiPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        qs = Product.objects.select_related('stock')
        if not self.request.user.is_superuser:
            qs = qs.filter(Q(is_active=True, clinic__is_active=True) |
                Q(clinic_id__in=managed_clinic_ids(self.request.user, [ClinicMembership.Role.ADMIN])))
        if 'clinic' in self.request.query_params:
            clinic = serializers.IntegerField(min_value=1).run_validation(self.request.query_params['clinic'])
            qs = qs.filter(clinic_id=clinic)
        return qs

    def perform_create(self, serializer):
        require_admin(self.request.user, serializer.validated_data['clinic'].pk)
        serializer.save()

    def perform_update(self, serializer):
        require_admin(self.request.user, serializer.instance.clinic_id)
        serializer.save()

    def perform_destroy(self, instance):
        require_admin(self.request.user, instance.clinic_id)
        instance.is_active = False
        instance.save(update_fields=['is_active'])


class StockViewSet(viewsets.ModelViewSet):
    serializer_class = StockSerializer
    queryset = StockItem.objects.all()
    pagination_class = ApiPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        qs = StockItem.objects.select_related('product')
        if self.request.user.is_superuser:
            return qs
        return qs.filter(product__clinic_id__in=managed_clinic_ids(self.request.user, [ClinicMembership.Role.ADMIN]))

    def perform_create(self, serializer):
        product = serializer.validated_data['product']
        require_admin(self.request.user, product.clinic_id)
        with transaction.atomic():
            Product.objects.select_for_update().get(pk=product.pk)
            serializer.save()

    def perform_update(self, serializer):
        require_admin(self.request.user, serializer.instance.product.clinic_id)
        with transaction.atomic():
            Product.objects.select_for_update().get(pk=serializer.instance.product_id)
            serializer.instance = StockItem.objects.select_for_update().get(pk=serializer.instance.pk)
            serializer.save()

    def perform_destroy(self, instance):
        require_admin(self.request.user, instance.product.clinic_id)
        with transaction.atomic():
            Product.objects.select_for_update().get(pk=instance.product_id)
            instance.delete()


@extend_schema_view(create=extend_schema(request=OrderCreateSerializer, responses={201: OrderSerializer}))
class OrderViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer
    queryset = Order.objects.all()
    pagination_class = ApiPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        qs = Order.objects.prefetch_related('items__product')
        if self.request.user.is_superuser:
            return qs
        return qs.filter(Q(owner=self.request.user) | Q(clinic_id__in=managed_clinic_ids(self.request.user)))

    def create(self, request):
        serializer = OrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = create_order(request.user, serializer.validated_data)
        return Response(self.get_serializer(order).data, status=201)

    def change_status(self, request, expected, target):
        item = self.get_object()
        with transaction.atomic():
            item = Order.objects.select_for_update().get(pk=item.pk)
            if not has_clinic_role(request.user, item.clinic_id, CLINIC_MANAGERS):
                raise PermissionDenied('Clinic staff required.')
            if item.status != expected:
                raise ValidationError('Invalid order status transition.')
            item.status = target
            item.save(update_fields=['status'])
        return Response(self.get_serializer(item).data)

    @extend_schema(request=None, responses=OrderSerializer)
    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        return self.change_status(request, Order.Status.PENDING, Order.Status.CONFIRMED)

    @extend_schema(request=None, responses=OrderSerializer)
    @action(detail=True, methods=['post'])
    def ready(self, request, pk=None):
        return self.change_status(request, Order.Status.CONFIRMED, Order.Status.READY)

    @extend_schema(request=None, responses=OrderSerializer)
    @action(detail=True, methods=['post'])
    def pickup(self, request, pk=None):
        return self.change_status(request, Order.Status.READY, Order.Status.PICKED_UP)

    @extend_schema(request=None, responses=OrderSerializer)
    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        item = self.get_object()
        with transaction.atomic():
            item = Order.objects.select_for_update().get(pk=item.pk)
            cancel_order(item, request.user)
        return Response(self.get_serializer(item).data)


class PrescriptionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PrescriptionSerializer
    queryset = Prescription.objects.all()
    pagination_class = ApiPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.queryset.none()
        qs = Prescription.objects.all()
        if self.request.user.is_superuser:
            return qs
        return qs.filter(Q(pet__owner=self.request.user) | Q(clinic_id__in=managed_clinic_ids(self.request.user)))

    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not has_clinic_role(request.user, serializer.validated_data['clinic'].pk, CLINIC_MANAGERS):
            raise PermissionDenied('Clinic staff required.')
        serializer.save(issued_by=request.user)
        return Response(serializer.data, status=201)
