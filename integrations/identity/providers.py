"""Identity verification providers.

IMPORTANT: None of these performs official identity verification except AuthorizedNadraVerificationProvider,
which is intentionally disabled. CNIC format validation and OTP checks are NOT identity verification.
"""
from dataclasses import dataclass

from django.conf import settings

from apps.core.models import VerificationStatus
from apps.core.validators import is_synthetic_cnic


class ProviderNotAvailable(Exception):
    pass


@dataclass
class IdentityCheckResult:
    status: str
    provider: str
    reference: str = ""
    message: str = ""
    is_official: bool = False


class BaseIdentityVerificationProvider:
    code = "base"
    is_official = False

    def submit(self, identity_record) -> IdentityCheckResult:  # pragma: no cover - interface
        raise NotImplementedError


class ManualIdentityVerificationProvider(BaseIdentityVerificationProvider):
    """Queues the request for a human reviewer who inspects the uploaded documents.
    A positive outcome is recorded as MANUALLY_REVIEWED - never as official verification."""

    code = "manual"

    def submit(self, identity_record):
        return IdentityCheckResult(status=VerificationStatus.PENDING, provider=self.code,
                                   message="Queued for manual document review.")


class MockIdentityVerificationProvider(BaseIdentityVerificationProvider):
    """Demonstration only. Returns SIMULATED_APPROVAL for synthetic CNICs (prefix 00000-) and otherwise
    falls back to manual review. It never contacts any external system and never fabricates NADRA data."""

    code = "mock"

    def submit(self, identity_record):
        if is_synthetic_cnic(identity_record.cnic):
            return IdentityCheckResult(status=VerificationStatus.SIMULATED_APPROVAL, provider=self.code,
                                       reference=f"SIMULATED-ID-{str(identity_record.pk)[:8].upper()}",
                                       message="Simulated verification for a synthetic demonstration identity.")
        return ManualIdentityVerificationProvider().submit(identity_record)


class AuthorizedNadraVerificationProvider(BaseIdentityVerificationProvider):
    """Placeholder for a future, formally authorised NADRA integration (e.g. via an approved verification
    service agreement). Disabled: no endpoint, credentials or response format is assumed or invented."""

    code = "nadra"
    is_official = True

    def submit(self, identity_record):
        raise ProviderNotAvailable(
            "Official NADRA verification is not enabled. It requires institutional authorisation, credentials "
            "and a signed integration agreement."
        )


PROVIDERS = {p.code: p for p in (ManualIdentityVerificationProvider, MockIdentityVerificationProvider,
                                 AuthorizedNadraVerificationProvider)}


def get_identity_provider(code=None) -> BaseIdentityVerificationProvider:
    code = code or settings.IDENTITY_VERIFICATION_PROVIDER
    if code == "mock" and not settings.DEMO_MODE:
        code = "manual"  # the simulator is never active outside demonstration mode
    return PROVIDERS.get(code, ManualIdentityVerificationProvider)()
