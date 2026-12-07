"""Performance guards: list endpoints and pages use a constant number of queries regardless of row count
(no N+1), and stay within a generous time budget on synthetic data."""
import time

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.agreements import services as ag
from apps.core import scenario
from tests.conftest import jwt_for

pytestmark = [pytest.mark.django_db, pytest.mark.slow]


def _make_agreements(landlord, legal, n):
    prop = scenario.register_property(landlord, legal, title=f"Load test block {n}",
                                      units=[f"Unit {i:03d}" for i in range(n)])
    for unit in prop.units.all():
        ag.create_agreement(landlord, unit=unit, terms=scenario.default_terms())


def _queries(fn):
    with CaptureQueriesContext(connection) as ctx:
        fn()
    return len(ctx.captured_queries)


def test_agreement_list_queries_constant(api, client, verified):
    landlord = verified["landlord"]
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_for(landlord)}")
    client.force_login(landlord)
    _make_agreements(landlord, verified["legal"], 3)
    api_small = _queries(lambda: api.get("/api/v1/agreements/?page_size=100"))
    web_small = _queries(lambda: client.get(reverse("agreements:list")))
    _make_agreements(landlord, verified["legal"], 25)
    api_large = _queries(lambda: api.get("/api/v1/agreements/?page_size=100"))
    web_large = _queries(lambda: client.get(reverse("agreements:list")))
    assert api_large == api_small, (api_small, api_large)
    assert web_large <= web_small + 2, (web_small, web_large)

    start = time.perf_counter()
    for _ in range(10):
        assert api.get("/api/v1/agreements/?page_size=20").status_code == 200
    per_request = (time.perf_counter() - start) / 10
    assert per_request < 0.5, per_request  # generous budget; real numbers are recorded in docs/PERFORMANCE.md


def test_dashboard_queries_bounded(client, verified):
    landlord = verified["landlord"]
    client.force_login(landlord)
    _make_agreements(landlord, verified["legal"], 3)
    small = _queries(lambda: client.get(reverse("dashboards:home")))
    _make_agreements(landlord, verified["legal"], 20)
    large = _queries(lambda: client.get(reverse("dashboards:home")))
    assert large <= small + 2, (small, large)
