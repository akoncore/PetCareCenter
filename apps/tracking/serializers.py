import math
from rest_framework import serializers


class LocationSerializer(serializers.Serializer):
    lat = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90)
    lng = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180)
    accuracy = serializers.FloatField(min_value=0, max_value=100000, default=0)
    speed = serializers.FloatField(min_value=0, allow_null=True, required=False)
    recorded_at = serializers.DateTimeField(read_only=True)

    def validate(self, attrs):
        if any(value is not None and not math.isfinite(value) for key, value in attrs.items() if key in ('accuracy', 'speed')):
            raise serializers.ValidationError('Accuracy and speed must be finite.')
        return attrs


class EtaSerializer(serializers.Serializer):
    distance_m = serializers.IntegerField()
    duration_s = serializers.IntegerField()
    geometry = serializers.JSONField()
    estimated = serializers.BooleanField()
    provider = serializers.CharField()
