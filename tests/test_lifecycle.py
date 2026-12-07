"""Scenarios 14, 15, 16, 25, 26: expiry, renewal, termination, exclusive tenancy and concurrent activation."""
import threading
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import IntegrityError, connection, transaction

from apps.agreements import lifecycle, services as ag
from apps.agreements.jobs import run_all
from apps.agreements.models import RentalAgreement
from apps.audit.models import AuditLog
from apps.core import scenario
from apps.core.exceptions import DomainError


@pytest.mark.django_db
class TestExpiry:  # scenario 14
    def test_reminders_and_expiry(self, active, verified):
        end = active.end_date
        result = run_all(end - timedelta(days=30))
        assert result["expiry_reminders"] == 1
        assert verified["tenant"].notifications.filter(code="agreement_expiring").count() == 1
        assert verified["landlord"].notifications.filter(code="agreement_expiring").count() == 1
        run_all(end - timedelta(days=30))  # idempotent: same day again does not duplicate
        assert verified["tenant"].notifications.filter(code="agreement_expiring").count() == 1
        for days in (15, 7, 0):
            run_all(end - timedelta(days=days))
        assert verified["tenant"].notifications.filter(code="agreement_expiring").count() == 4
        result = run_all(end + timedelta(days=1))
        active.refresh_from_db()
        assert result["expired"] == 1 and active.status == "EXPIRED"
        assert verified["tenant"].notifications.filter(code="agreement_expired").exists()
        active.unit.refresh_from_db()
        assert active.unit.occupancy == "AVAILABLE"
        # each daily run leaves a signed audit checkpoint that verifies
        from apps.audit.models import AuditCheckpoint
        from apps.audit.services import verify_checkpoint
        cp = AuditCheckpoint.objects.order_by("-id").first()
        assert result["checkpoint_entries"] == cp.entry_count and verify_checkpoint(cp)

    def test_ready_agreement_activates_on_start_date(self, verified, unit):
        start = scenario.default_terms()["start_date"] + timedelta(days=10)
        agreement = scenario.agree_and_confirm(verified["landlord"], verified["tenant"], unit,
                                               scenario.default_terms(start=start), log=lambda *_: None)
        agreement = scenario.review_and_register(agreement, verified["landlord"], verified["legal"],
                                                 verified["police"], log=lambda *_: None)
        assert agreement.status == "READY_FOR_ACTIVATION"
        assert run_all(start - timedelta(days=1))["activated"] == 0
        assert run_all(start)["activated"] == 1
        agreement.refresh_from_db()
        assert agreement.status == "ACTIVE" and agreement.payments.count() == 12


@pytest.mark.django_db
class TestRenewalAndTermination:
    def test_renewal_creates_new_linked_version(self, active, verified):  # scenario 15
        rr = lifecycle.request_renewal(verified["tenant"], active, proposed_end_date=active.end_date + timedelta(
            days=365), proposed_monthly_rent=Decimal("33000"), notes="10% increase")
        lifecycle.respond_renewal(verified["landlord"], rr, True)
        rr.refresh_from_db()
        renewal = rr.renewal_agreement
        assert renewal.renewal_of_id == active.pk and renewal.status == "DRAFT"
        v = renewal.current_version
        assert v.version_number == 1 and v.terms.monthly_rent == Decimal("33000")
        assert v.terms.start_date == active.end_date + timedelta(days=1)
        assert renewal.parties.filter(user=verified["tenant"]).exists()
        active.refresh_from_db()
        assert active.status == "RENEWAL_REQUESTED"  # original stays in force until the renewal is activated
        assert active.current_version.locked_at  # original version untouched

    def test_termination_preserves_history(self, active, verified):  # scenario 16
        versions = list(active.versions.values_list("pk", "content_hash"))
        consents = active.consents.count()
        docs = active.generated_documents.count()
        tr = lifecycle.request_termination(verified["tenant"], active, reason="Relocating (fictional)",
                                           intended_vacation_date=active.start_date + timedelta(days=60))
        lifecycle.respond_termination(verified["landlord"], tr, True, "Agreed")
        lifecycle.complete_termination(verified["landlord"], tr)
        active.refresh_from_db()
        assert active.status == "TERMINATED" and active.closed_at
        assert list(active.versions.values_list("pk", "content_hash")) == versions
        assert active.consents.count() == consents
        assert active.generated_documents.count() == docs + 1  # termination acknowledgment added
        assert active.generated_documents.filter(doc_type="TERMINATION_ACK").exists()
        assert AuditLog.objects.filter(target_ref=active.reference, action__startswith="agreement.").count() >= 5

    def test_disputed_termination_goes_to_legal(self, active, verified):
        tr = lifecycle.request_termination(verified["landlord"], active, reason="Non-payment (fictional)",
                                           intended_vacation_date=active.start_date + timedelta(days=60))
        lifecycle.respond_termination(verified["tenant"], tr, False, "I dispute this")
        tr.refresh_from_db()
        assert tr.status == "DISPUTED"
        with pytest.raises(DomainError):
            lifecycle.complete_termination(verified["landlord"], tr)


@pytest.mark.django_db
class TestExclusiveTenancy:  # scenario 25
    def test_overlapping_agreement_refused(self, active, verified):
        with pytest.raises(DomainError):
            ag.create_agreement(verified["landlord"], unit=active.unit, terms=scenario.default_terms())

    def test_database_index_blocks_second_active(self, active, verified, unit):
        other_unit = active.property.units.exclude(pk=active.unit_id).first()
        second = ag.create_agreement(verified["landlord"], unit=other_unit, terms=scenario.default_terms())
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                RentalAgreement.objects.filter(pk=second.pk).update(unit=active.unit, status="ACTIVE")

    def test_shared_unit_allows_multiple(self, active, verified):
        other_unit = active.property.units.exclude(pk=active.unit_id).first()
        other_unit.allows_shared_tenancy = True
        other_unit.save()
        a = ag.create_agreement(verified["landlord"], unit=other_unit, terms=scenario.default_terms())
        b = ag.create_agreement(verified["landlord"], unit=other_unit, terms=scenario.default_terms())
        assert not a.is_exclusive and not b.is_exclusive


@pytest.mark.django_db(transaction=True)
def test_concurrent_activation_is_safe(verified, prop):  # scenario 26
    """Two READY agreements for the same exclusive unit are activated at the same moment from two threads.
    Exactly one may win; the other must fail cleanly. (The second agreement is forced onto the unit, simulating
    a race that slipped past the application-level overlap check.)"""
    unit_a, unit_b = prop.units.order_by("label")
    start = scenario.default_terms()["start_date"] + timedelta(days=5)
    agreements = []
    for unit, tenant in ((unit_a, verified["tenant"]), (unit_b, verified["tenant2"])):
        a = scenario.agree_and_confirm(verified["landlord"], tenant, unit, scenario.default_terms(start=start),
                                       log=lambda *_: None)
        agreements.append(scenario.review_and_register(a, verified["landlord"], verified["legal"],
                                                       verified["police"], log=lambda *_: None))
    assert all(a.status == "READY_FOR_ACTIVATION" for a in agreements)
    RentalAgreement.objects.filter(pk=agreements[1].pk).update(unit=unit_a)

    barrier = threading.Barrier(2)
    outcomes = []

    def worker(pk):
        try:
            barrier.wait(timeout=10)
            ag.activate_agreement(RentalAgreement.objects.get(pk=pk), system=True)
            outcomes.append("ok")
        except DomainError as exc:
            outcomes.append(exc.code)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(a.pk,)) for a in agreements]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(outcomes) == ["ok", "unit_conflict"], outcomes
    assert RentalAgreement.objects.filter(unit=unit_a, status="ACTIVE").count() == 1
