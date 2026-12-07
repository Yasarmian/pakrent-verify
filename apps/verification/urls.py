from django.urls import path

from . import views

app_name = "review"
urlpatterns = [
    path("legal/", views.legal_queue, name="legal_queue"),
    path("legal/<uuid:pk>/", views.legal_detail, name="legal_detail"),
    path("identity/", views.identity_queue, name="identity_queue"),
    path("identity/<uuid:pk>/", views.identity_detail, name="identity_detail"),
    path("ownership/", views.property_queue, name="property_queue"),
    path("ownership/<uuid:pk>/", views.property_detail, name="property_detail"),
    path("terminations/", views.termination_queue, name="termination_queue"),
    path("registrations/", views.registration_queue, name="registration_queue"),
    path("registrations/<uuid:pk>/", views.registration_detail, name="registration_detail"),
]
