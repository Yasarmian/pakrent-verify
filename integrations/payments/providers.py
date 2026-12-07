"""Future payment gateway interface. No money is moved in this build and no card data is ever stored."""


class BasePaymentProvider:
    code = "base"

    def create_payment_intent(self, payment_record):  # pragma: no cover - interface
        raise NotImplementedError

    def verify_callback(self, payload, signature):  # pragma: no cover - interface
        raise NotImplementedError


class ManualRecordOnlyProvider(BasePaymentProvider):
    """Payments are recorded manually by the landlord and acknowledged by the tenant."""

    code = "manual"

    def create_payment_intent(self, payment_record):
        raise NotImplementedError("Online payment is not enabled; record payments manually.")


# Placeholders for authorised integrations (bank transfer gateway, JazzCash, Easypaisa) - not implemented.
FUTURE_PROVIDERS = ["bank_gateway", "jazzcash", "easypaisa"]
