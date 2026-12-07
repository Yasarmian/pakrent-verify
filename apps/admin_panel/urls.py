from django.urls import path

from . import views

app_name = "admin_panel"
urlpatterns = [
    path("applications/", views.applications, name="applications"),
    path("stations/", views.stations, name="stations"),
    path("assignments/", views.assignments, name="assignments"),
    path("policies/", views.policies, name="policies"),
    path("district-admins/", views.district_admins, name="district_admins"),
    path("users/", views.users, name="users"),
    path("users/<uuid:pk>/", views.user_detail, name="user_detail"),
    path("role-requests/", views.role_requests, name="role_requests"),
    path("templates/", views.templates, name="templates"),
    path("settings/", views.system_settings, name="settings"),
    path("security/", views.security, name="security"),
    path("audit/", views.audit_trail, name="audit"),
]
