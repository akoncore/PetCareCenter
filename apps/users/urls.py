from django.urls import path
from apps.clinics.drivers import DriverProfileView
from rest_framework.routers import DefaultRouter
from .views import RegisterView, LoginView, LogoutView, MeView, InvitationViewSet

router = DefaultRouter()
router.register("invitations", InvitationViewSet, basename="invitation")
urlpatterns = [
    path("auth/driver-profile/", DriverProfileView.as_view(), name="driver-profile"),
    path("auth/register/", RegisterView.as_view(), name="register"),
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("auth/me/", MeView.as_view(), name="me"),
] + router.urls
