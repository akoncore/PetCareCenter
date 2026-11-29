from drf_spectacular.openapi import AutoSchema
from rest_framework import serializers


class ErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    fields = serializers.DictField(child=serializers.ListField(child=serializers.CharField()))


class ApiSchema(AutoSchema):
    def _get_response_bodies(self, direction='response'):
        responses = super()._get_response_bodies(direction)
        for status in (400, 401, 403, 404, 409, 429):
            responses.setdefault(str(status), self._get_response_for_code(ErrorSerializer, str(status), direction=direction))
        return responses
