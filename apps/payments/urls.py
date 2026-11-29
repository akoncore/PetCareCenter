from django.urls import path
from rest_framework.routers import DefaultRouter
from .views import PaymentViewSet, WebhookView

router = DefaultRouter()
router.register('payments', PaymentViewSet, basename='payment')
urlpatterns = [path('payments/webhook/<str:provider>/', WebhookView.as_view(), name='payment-webhook')] + router.urls
