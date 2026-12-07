"""SMS delivery providers. No commercial SMS gateway is configured in this build.

ConsoleSMSProvider writes to the application log (development/demo only). A production deployment must add a
licensed Pakistani SMS aggregator implementation of BaseSMSProvider and set SMS_PROVIDER accordingly.
"""
import logging

from django.conf import settings

logger = logging.getLogger("pakrent.sms")


class BaseSMSProvider:
    name = "base"

    def send(self, to_number: str, message: str) -> bool:  # pragma: no cover - interface
        raise NotImplementedError


class ConsoleSMSProvider(BaseSMSProvider):
    name = "console"

    def send(self, to_number, message):
        # Message bodies may contain one-time codes: log only to the console in development/demo, never to files.
        logger.info("SMS (console provider, not delivered) to %s***: %s", to_number[:5], message)
        return True


class DisabledSMSProvider(BaseSMSProvider):
    name = "disabled"

    def send(self, to_number, message):
        return False


_PROVIDERS = {"console": ConsoleSMSProvider, "disabled": DisabledSMSProvider}


def get_sms_provider() -> BaseSMSProvider:
    return _PROVIDERS.get(getattr(settings, "SMS_PROVIDER", "console"), DisabledSMSProvider)()
