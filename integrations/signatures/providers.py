"""Extension point for cryptographic / legally recognised electronic signatures.

The current build records *electronic consent* (OTP-confirmed acceptance of an exact content hash). That is not
an advanced electronic signature under the Electronic Transactions Ordinance 2002 and is not a substitute for
any signature, stamp paper, notarisation or registration required by law. A certification service provider
accredited by the Electronic Certification Accreditation Council would be integrated here.
"""


class BaseDigitalSignatureProvider:
    code = "base"
    produces_advanced_signature = False

    def sign(self, document_bytes: bytes, signer):  # pragma: no cover - interface
        raise NotImplementedError


class NotConfiguredSignatureProvider(BaseDigitalSignatureProvider):
    code = "none"

    def sign(self, document_bytes, signer):
        raise NotImplementedError("No accredited digital signature provider is configured.")
