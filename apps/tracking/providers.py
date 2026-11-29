import math
from abc import ABC, abstractmethod
from django.conf import settings
from rest_framework.exceptions import APIException


class Geocoder(ABC):
    @abstractmethod
    def geocode(self, address): ...


class MockGeocoder(Geocoder):
    def geocode(self, address):
        # No fabricated coordinates for real addresses; caller supplies coordinates.
        return None


class Router(ABC):
    @abstractmethod
    def route(self, origin, destination): ...


class MockRouter(Router):
    def route(self, origin, destination):
        lat1, lng1, lat2, lng2 = map(math.radians, [*origin, *destination])
        h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lng2-lng1)/2)**2
        distance = 6371000 * 2 * math.asin(min(1, math.sqrt(h)))
        return {'distance_m': round(distance), 'duration_s': round(distance / (30_000/3600)),
                'geometry': {'type': 'LineString', 'coordinates': [[origin[1], origin[0]], [destination[1], destination[0]]]},
                'estimated': True, 'provider': 'mock'}


class ExternalRouter(Router):
    """OSRM/OpenRouteService scaffold: no outbound geodata transfer until implemented."""
    def route(self, origin, destination):
        error = APIException('Route provider is not configured.')
        error.status_code = 503
        raise error


def get_router():
    return MockRouter() if settings.ROUTER_PROVIDER == 'mock' else ExternalRouter()
