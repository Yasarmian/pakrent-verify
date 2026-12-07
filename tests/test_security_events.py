"""Security events must survive the rollback of the transaction that was denied."""
import pytest
from django.test import override_settings

from apps.accounts import services
from apps.audit.models import SecurityEvent
from apps.core.exceptions import AuthorizationError


@pytest.mark.django_db(transaction=True, databases=["default", "side"])
@override_settings(SECURITY_EVENTS_SIDE_CONNECTION=True)
def test_denied_event_survives_rollback(people):
    before = SecurityEvent.objects.filter(kind="PRIVILEGE_ESCALATION").count()
    with pytest.raises(AuthorizationError):
        # register_user runs in an atomic block that is rolled back by the exception
        services.register_user(full_name="X", email="x@example.invalid", mobile_number="03001234567",
                               password="Synthetic-Pass-2026!x", account_type="DISTRICT_ADMIN", accepted_terms=True)
    assert SecurityEvent.objects.filter(kind="PRIVILEGE_ESCALATION").count() == before + 1


@pytest.mark.django_db(transaction=True, databases=["default", "side"])
@override_settings(SECURITY_EVENTS_SIDE_CONNECTION=True)
def test_denied_agreement_edit_is_recorded(people, unit):
    from apps.agreements import services as ag
    from apps.core import scenario

    agreement = ag.create_agreement(people["landlord"], unit=unit, terms=scenario.default_terms())
    with pytest.raises(AuthorizationError):
        ag.update_terms(people["tenant2"], agreement, {"monthly_rent": 1})
    assert SecurityEvent.objects.filter(kind="ACCESS_DENIED", user=people["tenant2"]).exists()
