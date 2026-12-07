from django.urls import path

from . import views

app_name = "agreements"
urlpatterns = [
    path("", views.agreement_list, name="list"),
    path("new/", views.agreement_create, name="create"),
    path("invitations/<str:token>/", views.invitation, name="invitation"),
    path("<uuid:pk>/", views.agreement_detail, name="detail"),
    path("<uuid:pk>/terms/", views.agreement_terms, name="terms"),
    path("<uuid:pk>/parties/", views.agreement_tenants, name="tenants"),
    path("<uuid:pk>/documents/", views.agreement_documents, name="documents"),
    path("<uuid:pk>/preview/", views.agreement_preview, name="preview"),
    path("<uuid:pk>/versions/", views.agreement_versions, name="versions"),
    path("<uuid:pk>/consent/", views.agreement_consent, name="consent"),
    path("<uuid:pk>/payments/", views.agreement_payments, name="payments"),
    path("<uuid:pk>/action/<slug:action>/", views.agreement_action, name="action"),
]
