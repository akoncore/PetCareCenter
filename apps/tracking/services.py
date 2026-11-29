import asyncio
import logging
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from apps.booking.access import visible_transport
from apps.booking.models import TransportRequest
from apps.booking.statuses import TransportStatus
from apps.clinics.access import has_clinic_role
from apps.clinics.models import ClinicMembership
from .models import LocationPing, LatestLocation
from .providers import get_router
from .serializers import LocationSerializer

ACTIVE_TRIP_STATES = (TransportStatus.CONFIRMED, TransportStatus.PICKED_UP, TransportStatus.AT_CLINIC)


class LocationThrottle(SimpleRateThrottle):
    scope = 'location'

    def get_rate(self):
        return settings.LOCATION_RATE

    def get_cache_key(self, request, view):
        return f'location:{request.user.pk}:{view.kwargs.get("pk")}'

    def allow_request(self, request, view):
        return True if request.method != 'POST' else super().allow_request(request, view)


def visible_trip(user, pk):
    trip = get_object_or_404(TransportRequest.objects.select_related('appointment__clinic'), pk=pk)
    if not visible_transport(user).filter(pk=trip.pk).exists():
        raise PermissionDenied('You cannot access this trip.')
    return trip


def publish_location(pk, lat, lng):
    async def send():
        await asyncio.wait_for(get_channel_layer().group_send(f'transport.{pk}',
            {'type': 'resource.location', 'id': pk, 'lat': lat, 'lng': lng}), timeout=2)
    try:
        async_to_sync(send)()
    except Exception:
        logging.getLogger('petcare.tracking').exception('location_delivery_failed')


def location(request, pk):
    trip = visible_trip(request.user, pk)
    if request.method == 'GET':
        if trip.status not in ACTIVE_TRIP_STATES:
            raise PermissionDenied('Location is only visible during an active trip.')
        last = get_object_or_404(LatestLocation, transport=trip)
        return Response(LocationSerializer(last).data)
    serializer = LocationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        trip = TransportRequest.objects.select_for_update().get(pk=trip.pk)
        if trip.assigned_driver_id != request.user.pk or not has_clinic_role(
            request.user, trip.appointment.clinic_id, [ClinicMembership.Role.TRANSPORT]
        ):
            raise PermissionDenied('Only the assigned active driver may send location.')
        if trip.status not in ACTIVE_TRIP_STATES:
            raise ValidationError('Trip is not active.')
        data = {**serializer.validated_data, 'driver': request.user, 'recorded_at': timezone.now()}
        ping = LocationPing.objects.create(transport=trip, **data)
        LatestLocation.objects.update_or_create(transport=trip, defaults=data)
        transaction.on_commit(lambda: publish_location(trip.pk, str(ping.lat), str(ping.lng)))
    return Response(LocationSerializer(ping).data, status=201)


def eta(request, pk):
    trip = visible_trip(request.user, pk)
    if trip.status not in ACTIVE_TRIP_STATES:
        raise PermissionDenied('ETA is only visible during an active trip.')
    last = get_object_or_404(LatestLocation, transport=trip)
    if trip.status == TransportStatus.CONFIRMED:
        target = (trip.pickup_latitude, trip.pickup_longitude)
    elif trip.status == TransportStatus.PICKED_UP:
        target = (trip.appointment.clinic.latitude, trip.appointment.clinic.longitude)
    else:
        target = (trip.return_latitude, trip.return_longitude)
    if None in target:
        raise ValidationError('Destination coordinates are required for ETA.')
    return Response(get_router().route((float(last.lat), float(last.lng)), tuple(map(float, target))))
