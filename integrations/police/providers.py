"""Police registration providers.

No official police API exists in this build and none is invented. Simulated outcomes are always labelled
SIMULATED_APPROVAL with a "SIMULATED-" reference and can never become OFFICIALLY_CONFIRMED.
"""
from dataclasses import dataclass

from django.conf import settings

from apps.core.models import VerificationStatus


class ProviderNotAvailable(Exception):
    pass


@dataclass
class RegistrationOutcome:
    status: str
    reference: str
    is_simulated: bool


class BasePoliceRegistrationProvider:
    code = "base"
    is_simulated = True
    allows_official_reference = False

    def submit(self, registration_request):
        """Called when the application is forwarded. Must not transmit data unless authorised."""
        return None

    def approval_outcome(self, registration_request, officer, official_reference=""):  # pragma: no cover
        raise NotImplementedError


class MockPoliceRegistrationProvider(BasePoliceRegistrationProvider):
    """Demonstration provider: the officer's decision is recorded as a simulated registration."""

    code = "mock"
    is_simulated = True

    def approval_outcome(self, registration_request, officer, official_reference=""):
        ref = f"SIMULATED-REG-{registration_request.reference_suffix}"
        return RegistrationOutcome(VerificationStatus.SIMULATED_APPROVAL, ref, True)


class ManualAuthorizedRegistrationProvider(BasePoliceRegistrationProvider):
    """An authorised officer registers the tenancy in the official (offline) police system and records the
    official reference number here. Only allowed when DEMO_MODE is off and the officer is not a demo account."""

    code = "manual"
    is_simulated = False
    allows_official_reference = True

    def approval_outcome(self, registration_request, officer, official_reference=""):
        if settings.DEMO_MODE or officer.is_demo_account:
            raise ProviderNotAvailable("Official registration cannot be recorded in demonstration mode "
                                       "or by a demonstration account.")
        if not official_reference.strip():
            raise ProviderNotAvailable("An official registration reference number is required.")
        return RegistrationOutcome(VerificationStatus.OFFICIALLY_CONFIRMED, official_reference.strip()[:60], False)


class FutureOfficialPoliceRegistrationProvider(BasePoliceRegistrationProvider):
    """Reserved for an authorised electronic integration with a provincial police tenant-registration system.
    Disabled: requires legal basis, institutional agreement, credentials and a published interface."""

    code = "official"
    is_simulated = False

    def submit(self, registration_request):
        raise ProviderNotAvailable("No authorised police integration is configured.")

    def approval_outcome(self, registration_request, officer, official_reference=""):
        raise ProviderNotAvailable("No authorised police integration is configured.")


PROVIDERS = {p.code: p for p in (MockPoliceRegistrationProvider, ManualAuthorizedRegistrationProvider,
                                 FutureOfficialPoliceRegistrationProvider)}


def get_police_provider(code=None) -> BasePoliceRegistrationProvider:
    code = code or settings.POLICE_VERIFICATION_PROVIDER
    if settings.DEMO_MODE:
        code = "mock"  # demonstration mode can only ever simulate
    return PROVIDERS.get(code, MockPoliceRegistrationProvider)()
