from django.conf import settings
from rest_framework.throttling import SimpleRateThrottle


class LoginThrottle(SimpleRateThrottle):
    scope = 'auth_login'

    def get_rate(self):
        return settings.AUTH_LOGIN_RATE

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class RegisterThrottle(LoginThrottle):
    scope = 'auth_register'

    def get_rate(self):
        return settings.AUTH_REGISTER_RATE
