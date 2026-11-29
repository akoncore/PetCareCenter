from rest_framework.routers import DefaultRouter
from .views import ProductViewSet, CategoryViewSet, StockViewSet, OrderViewSet, PrescriptionViewSet

router = DefaultRouter()
router.register('products', ProductViewSet, basename='product')
router.register('product-categories', CategoryViewSet, basename='product-category')
router.register('stock', StockViewSet, basename='stock')
router.register('orders', OrderViewSet, basename='order')
router.register('prescriptions', PrescriptionViewSet, basename='prescription')
urlpatterns = router.urls
