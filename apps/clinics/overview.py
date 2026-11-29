from drf_spectacular.utils import extend_schema
from apps.core.contracts import OverviewResponse
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.booking.models import Appointment, TransportRequest
from .access import has_clinic_role, managed_clinic_ids, CLINIC_MANAGERS
from .models import Clinic


class OverviewQuery(serializers.Serializer):
    clinic = serializers.IntegerField(min_value=1, required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    status = serializers.ChoiceField(choices=Appointment.Status.choices, required=False)

    def validate(self, attrs):
        if attrs.get('date_from') and attrs.get('date_to') and attrs['date_from'] > attrs['date_to']:
            raise ValidationError('date_from must not exceed date_to.')
        return attrs


class OverviewView(APIView):
    @extend_schema(parameters=[OverviewQuery], responses=OverviewResponse)
    def get(self, request):
        query = OverviewQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        clinic_id = data.get('clinic')
        if clinic_id is None:
            ids = list(Clinic.objects.values_list('pk', flat=True)[:2]) if request.user.is_superuser else list(managed_clinic_ids(request.user))
            if not ids:
                raise PermissionDenied('Clinic staff required.')
            if len(ids) != 1:
                raise ValidationError({'clinic': 'Choose a clinic.'})
            clinic_id = ids[0]
        if not has_clinic_role(request.user, clinic_id, CLINIC_MANAGERS):
            raise PermissionDenied('Clinic staff required.')
        appointments = Appointment.objects.select_related('pet', 'service', 'owner', 'transport').filter(clinic_id=clinic_id).order_by('starts_at', 'pk')
        if data.get('date_from'):
            appointments = appointments.filter(starts_at__date__gte=data['date_from'])
        if data.get('date_to'):
            appointments = appointments.filter(starts_at__date__lte=data['date_to'])
        if data.get('status'):
            appointments = appointments.filter(status=data['status'])
        rows = []
        queue = []
        counts = {state: 0 for state in Appointment.Status.values}
        for item in appointments:
            counts[item.status] += 1
            transport = getattr(item, 'transport', None)
            trip = None if transport is None else {
                'id': transport.pk, 'status': transport.status, 'assigned_driver': transport.assigned_driver_id,
                'pickup_address': transport.pickup_address, 'appointment': item.pk,
            }
            rows.append({'id': item.pk, 'status': item.status, 'starts_at': item.starts_at,
                         'pet_name': item.pet.name, 'service_name': item.service.name,
                         'owner_name': f'{item.owner.first_name} {item.owner.last_name}'.strip(), 'transport': trip})
            if trip and transport.status not in (TransportRequest.Status.REJECTED, TransportRequest.Status.RETURNED):
                queue.append(trip)
        counts['total'] = len(rows)
        counts['transport_queue'] = len(queue)
        return Response({'clinic': clinic_id, 'counters': counts, 'appointments': rows, 'transport_queue': queue})
