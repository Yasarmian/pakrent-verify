from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme


class StatefulJWTScheme(SimpleJWTScheme):
    target_class = "apps.api.authentication.StatefulJWTAuthentication"
    name = "jwtAuth"
