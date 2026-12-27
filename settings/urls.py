from django.views.generic import TemplateView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from apps.booking.reminders import RemindersView
from apps.clinics.overview import OverviewView
from django.contrib import admin
from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static
from apps.core.health import live, ready

urlpatterns = [
    path("", TemplateView.as_view(template_name="transport.html")),
    path("api/", include("apps.pharmacy.urls")),
    path("api/", include("apps.payments.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/reminders/", RemindersView.as_view(), name="reminders"),
    path("api/overview/", OverviewView.as_view(), name="overview"),
    path("health/live/", live),
    path("health/ready/", ready),
    path("admin/", admin.site.urls),
    path("api/", include("apps.users.urls")),
    path("api/", include("apps.clinics.urls")),
    path("api/", include("apps.pets.urls")),
    path("api/", include("apps.booking.urls")),
]
if settings.DEBUG:
    urlpatterns += [path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui")]
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
