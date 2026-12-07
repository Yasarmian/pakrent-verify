"""Shared fixtures. All data is synthetic; demo accounts use the reserved .invalid domain and 00000- CNICs."""
import pytest
from django.core.cache import cache

from apps.core import scenario


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()  # rate-limit buckets live in the cache
    yield
    cache.clear()


@pytest.fixture
def ref(db):
    from apps.core.demo_data import seed_reference_data

    seed_reference_data()


@pytest.fixture
def people(ref):
    from apps.core.demo_data import seed_demo_accounts

    _creds, users = seed_demo_accounts(reset_passwords=False)
    return users


@pytest.fixture
def verified(people):
    for key in ("landlord", "tenant", "tenant2"):
        scenario.verify_identity(people[key])
    return people


@pytest.fixture
def prop(verified):
    return scenario.register_property(verified["landlord"], verified["legal"])


@pytest.fixture
def unit(prop):
    return prop.units.order_by("label").first()


@pytest.fixture
def confirmed(verified, unit):
    """An agreement both parties have confirmed (PARTIES_CONFIRMED), references added."""
    return scenario.agree_and_confirm(verified["landlord"], verified["tenant"], unit, scenario.default_terms(),
                                      log=lambda *_: None)


@pytest.fixture
def active(confirmed, verified):
    return scenario.review_and_register(confirmed, verified["landlord"], verified["legal"], verified["police"],
                                        log=lambda *_: None)


def login_client(client, user):
    """Session login that also marks MFA as completed (as the real MFA view does)."""
    client.force_login(user)
    session = client.session
    session["mfa_verified_at"] = 1
    session.save()
    return client


@pytest.fixture
def api():
    from rest_framework.test import APIClient

    return APIClient()


def jwt_for(user):
    from rest_framework_simplejwt.tokens import RefreshToken

    return str(RefreshToken.for_user(user).access_token)
