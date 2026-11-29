from drf_spectacular.utils import extend_schema
from apps.core.contracts import ReminderQuery, ReminderResponse
from datetime import timedelta
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import Appointment, TransportRequest


class RemindersView(APIView):
    @extend_schema(parameters=[ReminderQuery], responses=ReminderResponse(many=True))
    def get(self, request):
        class Query(serializers.Serializer):
            hours = serializers.IntegerField(min_value=1, max_value=8760, default=72)
        query = Query(data=request.query_params)
        query.is_valid(raise_exception=True)
        now = timezone.now()
        appointments = Appointment.objects.filter(
            owner=request.user, status=Appointment.Status.BOOKED,
            starts_at__gte=now, starts_at__lte=now + timedelta(hours=query.validated_data['hours']),
        ).select_related('pet', 'service', 'transport__assigned_driver').order_by('starts_at', 'pk')
        result = []
        for item in appointments:
            transport = getattr(item, 'transport', None)
            driver = transport.assigned_driver if transport else None
            row = {'type': 'appointment', 'appointment': item.pk, 'starts_at': item.starts_at,
                   'pet_name': item.pet.name, 'service_name': item.service.name,
                   'pickup_address': transport.pickup_address if transport else None,
                   'driver_name': f'{driver.first_name} {driver.last_name}'.strip() if driver else None,
                   'transport_status': transport.status if transport else None}
            result.append(row)
            if transport and transport.status == TransportRequest.Status.CONFIRMED:
                result.append({**row, 'type': 'pickup'})
        return Response(result)
