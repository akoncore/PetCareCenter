from rest_framework import serializers
from .models import Appointment, TransportRequest


class BaseQuery(serializers.Serializer):
    clinic = serializers.IntegerField(min_value=1, required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    ordering = serializers.CharField(required=False)

    def validate(self, attrs):
        if attrs.get('date_from') and attrs.get('date_to') and attrs['date_from'] > attrs['date_to']:
            raise serializers.ValidationError('date_from must not exceed date_to.')
        return attrs


class AppointmentQuery(BaseQuery):
    status = serializers.ChoiceField(choices=Appointment.Status.choices, required=False)
    pet = serializers.UUIDField(required=False)
    search = serializers.CharField(required=False, allow_blank=True)


class TransportQuery(BaseQuery):
    status = serializers.ChoiceField(choices=TransportRequest.Status.choices, required=False)
    assigned_driver = serializers.IntegerField(min_value=1, required=False)


def filter_bookings(qs, params, transport=False):
    serializer = (TransportQuery if transport else AppointmentQuery)(data=params)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    prefix = 'appointment__' if transport else ''
    lookups = {'clinic': prefix + 'clinic_id', 'status': 'status', 'pet': 'pet_id',
               'assigned_driver': 'assigned_driver_id', 'search': 'pet__name__icontains',
               'date_from': prefix + 'starts_at__date__gte', 'date_to': prefix + 'starts_at__date__lte'}
    for key, value in data.items():
        if key in lookups:
            qs = qs.filter(**{lookups[key]: value})
    fields = {'id': 'pk', 'status': 'status', 'starts_at': prefix + 'starts_at'}
    fields['updated_at' if transport else 'created_at'] = 'updated_at' if transport else 'created_at'
    order = []
    for field in data.get('ordering', 'starts_at').split(','):
        name = field.lstrip('-')
        if name not in fields or field.startswith('--'):
            raise serializers.ValidationError({'ordering': 'Unsupported ordering field.'})
        order.append(('-' if field.startswith('-') else '') + fields[name])
    return qs.order_by(*order, 'pk')
