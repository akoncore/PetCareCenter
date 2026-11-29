from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.exceptions import SlotConflict
from .models import Appointment

SLOT_STEP_MINUTES = 30
WEEKDAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')


def slot_available(clinic, service, start, exclude_id=None, appointments=None):
    """Shared calendar validation and overlap predicate; caller locks clinic for writes."""
    if start <= timezone.now():
        raise ValidationError({'starts_at': 'Choose a future slot.'})
    if service.duration_minutes < 1:
        raise ValidationError({'service': 'Invalid service duration.'})
    end = start + timedelta(minutes=service.duration_minutes)
    if clinic.opening_hours:
        zone = ZoneInfo(clinic.timezone)
        local = start.astimezone(zone)
        windows = clinic.opening_hours.get(WEEKDAYS[local.weekday()], [])
        if not any(
            datetime.combine(local.date(), time.fromisoformat(a), zone) <= start
            and end <= datetime.combine(local.date(), time.fromisoformat(b), zone)
            for a, b in windows
        ):
            raise ValidationError({'starts_at': 'Appointment must fit clinic opening hours.'})
    if appointments is None:
        appointments = Appointment.objects.select_related('service').filter(
            clinic=clinic, status=Appointment.Status.BOOKED, starts_at__lt=end,
        )
    return not any(
        row.pk != exclude_id and row.starts_at < end
        and row.starts_at + timedelta(minutes=row.service.duration_minutes) > start
        for row in appointments
    )


def ensure_slot_available(clinic, service, start, exclude_id=None):
    if not slot_available(clinic, service, start, exclude_id):
        raise SlotConflict()


def day_slots(clinic, service, day):
    zone = ZoneInfo(clinic.timezone)
    cursor = datetime.combine(day, time.min, zone)
    stop = datetime.combine(day + timedelta(days=1), time.min, zone)
    appointments = list(Appointment.objects.select_related('service').filter(
        clinic=clinic, status=Appointment.Status.BOOKED, starts_at__lt=stop,
        starts_at__gte=cursor - timedelta(days=46),
    ))
    slots = []
    while cursor < stop:
        try:
            available = slot_available(clinic, service, cursor, appointments=appointments)
        except ValidationError:
            pass
        else:
            slots.append({'starts_at': cursor.isoformat(), 'available': available})
        cursor += timedelta(minutes=SLOT_STEP_MINUTES)
    return {'date': day.isoformat(), 'timezone': clinic.timezone, 'slots': slots}
