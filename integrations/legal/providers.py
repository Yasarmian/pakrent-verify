"""Legal review providers. The platform records a reviewer's decision; it does not notarise.

`ManualLegalReviewProvider` records the decision of an approved professional. Physical notary attestation (as
required, e.g., by s.3(4) of the KP Restriction of Rented Buildings (Security) Act 2014) happens outside the
platform; the reviewer may upload the attested copy and record its reference.
"""


class BaseLegalReviewProvider:
    code = "base"
    is_official_notarization = False


class ManualLegalReviewProvider(BaseLegalReviewProvider):
    code = "manual"


class FutureENotarizationProvider(BaseLegalReviewProvider):
    """Reserved for a lawful e-notarisation service, should one be authorised. Disabled."""

    code = "e_notary"

    def __init__(self):
        raise NotImplementedError("No authorised electronic notarisation service is available.")


def get_legal_provider():
    return ManualLegalReviewProvider()
