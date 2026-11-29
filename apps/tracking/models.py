from django.conf import settings
from django.db import models
from django.utils import timezone


class Position(models.Model):
    lat = models.DecimalField(max_digits=9, decimal_places=6)
    lng = models.DecimalField(max_digits=9, decimal_places=6)
    accuracy = models.FloatField(default=0)
    speed = models.FloatField(null=True, blank=True)
    recorded_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        abstract = True


class LocationPing(Position):
    transport = models.ForeignKey('booking.TransportRequest', on_delete=models.CASCADE, related_name='location_history')
    driver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)


class LatestLocation(Position):
    transport = models.OneToOneField('booking.TransportRequest', on_delete=models.CASCADE, related_name='last_location')
    driver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
