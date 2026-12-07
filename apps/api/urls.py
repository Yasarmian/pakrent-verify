from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from . import views as v

app_name = "api"
urlpatterns = [
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api:schema"), name="docs"),
    # auth
    path("auth/register/", v.RegisterView.as_view(), name="register"),
    path("auth/login/", v.LoginView.as_view(), name="login"),
    path("auth/logout/", v.LogoutView.as_view(), name="logout"),
    path("auth/token/refresh/", v.RefreshView.as_view(), name="token_refresh"),
    path("auth/verify-email/", v.VerifyEmailView.as_view(), name="verify_email"),
    path("auth/verify-otp/", v.VerifyOTPView.as_view(), name="verify_otp"),
    path("auth/password-reset/", v.PasswordResetView.as_view(), name="password_reset"),
    # profile
    path("profile/", v.ProfileView.as_view(), name="profile"),
    path("profile/identity-verification/", v.IdentityVerificationView.as_view(), name="identity_verification"),
    # properties
    path("properties/", v.PropertyListCreate.as_view(), name="properties"),
    path("properties/<uuid:pk>/", v.PropertyDetail.as_view(), name="property"),
    path("properties/<uuid:pk>/units/", v.PropertyUnits.as_view(), name="property_units"),
    path("properties/<uuid:pk>/verification/", v.PropertyVerification.as_view(), name="property_verification"),
    # agreements
    path("agreements/", v.AgreementListCreate.as_view(), name="agreements"),
    path("agreements/<uuid:pk>/", v.AgreementDetail.as_view(), name="agreement"),
    path("agreements/<uuid:pk>/invite/", v.AgreementInvite.as_view(), name="agreement_invite"),
    path("agreements/<uuid:pk>/accept/", v.AgreementAccept.as_view(), name="agreement_accept"),
    path("agreements/<uuid:pk>/request-correction/", v.AgreementRequestCorrection.as_view(),
         name="agreement_correction"),
    path("agreements/<uuid:pk>/consent/", v.AgreementConsent.as_view(), name="agreement_consent"),
    path("agreements/<uuid:pk>/submit/", v.AgreementSubmit.as_view(), name="agreement_submit"),
    path("agreements/<uuid:pk>/versions/", v.AgreementVersions.as_view(), name="agreement_versions"),
    path("agreements/<uuid:pk>/document/", v.AgreementDocument.as_view(), name="agreement_document"),
    path("agreements/<uuid:pk>/renew/", v.AgreementRenew.as_view(), name="agreement_renew"),
    path("agreements/<uuid:pk>/terminate/", v.AgreementTerminate.as_view(), name="agreement_terminate"),
    path("documents/download/<str:token>/", v.DocumentDownload.as_view(), name="download"),
    # verification
    path("verification/requests/", v.VerificationRequestList.as_view(), name="verification_requests"),
    path("verification/requests/<uuid:pk>/", v.VerificationRequestDetail.as_view(), name="verification_request"),
    path("verification/requests/<uuid:pk>/decision/", v.VerificationDecisionView.as_view(),
         name="verification_decision"),
    path("verify/<str:token>/", v.PublicVerifyView.as_view(), name="public_verify"),
    # police registration
    path("registrations/", v.RegistrationList.as_view(), name="registrations"),
    path("registrations/<uuid:pk>/", v.RegistrationDetail.as_view(), name="registration"),
    path("registrations/<uuid:pk>/request-correction/", v.RegistrationRequestCorrection.as_view(),
         name="registration_correction"),
    path("registrations/<uuid:pk>/decision/", v.RegistrationDecision.as_view(), name="registration_decision"),
    # notifications & dashboards
    path("notifications/", v.NotificationList.as_view(), name="notifications"),
    path("notifications/<uuid:pk>/read/", v.NotificationRead.as_view(), name="notification_read"),
    path("dashboard/summary/", v.DashboardSummary.as_view(), name="dashboard_summary"),
    path("dashboard/statistics/", v.DashboardStatistics.as_view(), name="dashboard_statistics"),
]
