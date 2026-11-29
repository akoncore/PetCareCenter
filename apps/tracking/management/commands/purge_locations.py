from datetime import timedelta
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from apps.tracking.models import LocationPing, LatestLocation


class Command(BaseCommand):
    help = 'Delete expired personal location history and stale latest positions.'

    def handle(self, *args, **options):
        if settings.LOCATION_RETENTION_DAYS < 1:
            raise CommandError('LOCATION_RETENTION_DAYS must be positive.')
        cutoff = timezone.now() - timedelta(days=settings.LOCATION_RETENTION_DAYS)
        count, _ = LocationPing.objects.filter(recorded_at__lt=cutoff).delete()
        LatestLocation.objects.filter(recorded_at__lt=cutoff).delete()
        self.stdout.write(f'Deleted {count} expired location pings.')
