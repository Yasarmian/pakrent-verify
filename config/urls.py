from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.i18n import JavaScriptCatalog

admin.site.site_header = "PakRent Verify administration"
admin.site.site_title = "PakRent Verify"

urlpatterns = [
    path("", include("apps.core.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("dashboard/", include("apps.dashboards.urls")),
    path("properties/", include("apps.properties.urls")),
    path("agreements/", include("apps.agreements.urls")),
    path("review/", include("apps.verification.urls")),
    path("documents/", include("apps.documents.urls")),
    path("verify/", include("apps.documents.verify_urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("admin-panel/", include("apps.admin_panel.urls")),
    path("i18n/", include("django.conf.urls.i18n")),
    path("jsi18n/", JavaScriptCatalog.as_view(), name="javascript-catalog"),
    path("api/v1/", include("apps.api.urls")),
    # Django admin is a break-glass tool for system administrators; its path is configurable and it is
    # additionally restricted to superusers with MFA by apps.core.middleware.
    path(settings.DJANGO_ADMIN_PATH, admin.site.urls),
]

handler403 = "apps.core.views.error_403"
handler404 = "apps.core.views.error_404"
handler500 = "apps.core.views.error_500"
