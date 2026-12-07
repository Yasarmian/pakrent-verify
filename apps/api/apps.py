from django.apps import AppConfig


class ApiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.api"
    verbose_name = "REST API v1"

    def ready(self):
        from . import schema  # noqa: F401  (registers the OpenAPI auth extension)
