# 23–24. Testing documentation and results

All results on this page come from actual runs on 2026-12-07 in the development environment (Python 3.13,
PostgreSQL 16, Linux, 4 vCPU Intel Xeon 2.3 GHz, 15 GB RAM). Nothing is estimated.

## Strategy

| Level | Tooling | What |
|---|---|---|
| Unit / service | pytest + pytest-django | Business rules in services (state machine, consent, OTP, routing, payments, crypto, validators) |
| Integration | pytest, real PostgreSQL | DB triggers, partial unique indexes, row locks, transactions, backup/restore with `pg_dump`/`pg_restore` |
| Web | Django test client | Every page for every role (no 500s), role access matrix, CSRF, security headers, RTL |
| API | DRF APIClient | Full flow with JWT, error envelope, scoping, idempotency |
| Security | pytest | IDOR, privilege escalation, jurisdiction, uploads (EICAR, PDF JavaScript, oversize, wrong type, image metadata), OTP abuse, audit tamper detection |
| Concurrency | threaded test (`transaction=True`) | Two activations of the same exclusive unit at once |
| Performance | query-count tests + `scripts/load_test.py` | N+1 protection; throughput/latency (PERFORMANCE.md) |
| Static | `manage.py check`, `makemigrations --check`, `spectacular --validate` | Configuration, migrations, OpenAPI |

## How to run

```bash
pytest                                             # all tests (uses config.settings.testing)
pytest --cov=apps --cov=integrations --cov-report=term-missing
pytest tests/test_workflow.py -k consent           # a subset
```

CI (`.github/workflows/ci.yml`) runs check, makemigrations --check, compilemessages, OpenAPI validation,
collectstatic and the full suite with coverage against a PostgreSQL 16 service container on each push/PR.

## Results

| Run | Result |
|---|---|
| Full suite | **139 collected, 139 passed, 0 failed**, 95.8 s wall time (2026-12-08 re-run after setup fixes: 140 passed) |
| Line coverage, all of `apps/` + `integrations/` | **81 %** (6,693 statements, 1,255 missed) — includes views/forms/templates code paths |
| Line coverage, critical logic modules (below) | **89 %** (2,168 statements, 242 missed) |
| `manage.py check` | no issues |
| `makemigrations --check` | no changes |
| OpenAPI (`spectacular --validate`) | 0 errors, 7 warnings (4 enum-name collisions, 3 operationId collisions resolved with suffixes; cosmetic) |

Critical modules and their coverage: accounts/services 93 %, agreements/services 87 %, agreements/lifecycle 92 %,
agreements/jobs 89 %, consents/services 82 %, audit/services 94 %, verification/services 92 %, verification/legal 89 %,
registrations/services 84 %, documents/generation 90 %, documents/services 90 %, identities/services 85 %,
properties/services 93 %, jurisdictions/services 90 %, payments/services 98 %, notifications/services 92 %,
dashboards/services 100 %, core/crypto 81 %, core/validators 85 %, core/authz 73 %, api/authentication 92 %,
api/permissions 100 %, integrations/identity 100 %, integrations/police 89 %, integrations/storage/scanner 69 %
(ClamAV branch untested: no daemon in CI).

The 85 % target is met for critical logic (89 %) but **not** for the whole code base (81 %); the gap is mainly in
web views and forms for admin pages, which are exercised by the every-page smoke test for rendering but not for every
POST branch.

## Required test scenarios → tests

| # | Scenario | Test(s) |
|---|---|---|
| 1 | Landlord creates an account | `test_accounts.py::test_landlord_creates_account` |
| 2 | Tenant creates an account | `test_tenant_creates_account` |
| 3 | User verifies contact information | `test_user_verifies_contact_information` |
| 4 | Landlord registers a property | `test_workflow.py::test_landlord_registers_property` |
| 5 | Landlord creates an agreement | `test_create_invite_accept_confirm` |
| 6 | Tenant receives an invitation | `test_create_invite_accept_confirm` (notification asserted) |
| 7 | Tenant accepts | `test_create_invite_accept_confirm`, `test_invitation_bound_to_invitee_email` |
| 8 | Both parties confirm the same version | `test_create_invite_accept_confirm` |
| 9 | Legal officer reviews | `test_legal_and_police_processing` |
| 10 | Police officer processes registration | `test_legal_and_police_processing` |
| 11 | PDF generated with hash and demonstration label | `test_pdf_generated_with_hash_and_demo_label` |
| 12 | QR opens verification page | `test_qr_url_opens_verification_page` |
| 13 | Modified PDF fails integrity check | `test_modified_pdf_fails_integrity_check` |
| 14 | Expiry reminders and expiry | `test_lifecycle.py::TestExpiry::test_reminders_and_expiry` |
| 15 | Renewal creates a new linked version | `test_renewal_creates_new_linked_version`, `test_renewal_activation_expires_original` |
| 16 | Termination preserves history | `test_termination_preserves_history`, `test_disputed_termination_goes_to_legal` |
| 17 | Unauthorised user cannot download documents | `test_authz.py::TestPrivateDocuments` (7 tests) |
| 18 | Tenant cannot access another tenant's agreement | `TestTenantIsolation` (web + API) |
| 19 | Landlord cannot modify a finalised version | `test_landlord_cannot_modify_finalized_version`, `test_finalized_documents_immutable` |
| 20 | Police officer cannot access another jurisdiction | `TestPoliceJurisdiction` (4 tests, incl. `test_legal_officer_outside_district`) |
| 21 | Ordinary user cannot become admin / gain privileges | `test_accounts.py::TestPrivilegeEscalation` (9 tests) |
| 22 | Modified agreement invalidates consent | `test_modified_agreement_invalidates_consent`, `test_consent_with_stale_hash_rejected` |
| 23 | Malicious files rejected | `test_uploads.py` (6 tests) |
| 24 | Expired OTP rejected | `test_expired_otp_rejected`, `test_otp_attempt_limit`, `test_otp_single_use_and_hashed`, `test_otp_bound_to_purpose` |
| 25 | Duplicate active tenancy for one unit refused | `TestExclusiveTenancy` (3 tests) |
| 26 | Concurrent activation is safe | `test_concurrent_activation_is_safe` (2 threads, real transactions) |
| 27 | Simulated registration never shown as official | `TestSimulatedNeverOfficial` (4 tests), `test_public_status_labels_simulation` |
| 28 | Public verification hides sensitive data | `test_public_verification_hides_sensitive_data` |
| 29 | Backup and restore | `test_backup_restore.py::test_backup_and_restore` (pg_dump → pg_restore into a new DB, row counts and audit chain verified) |

## Defects found by testing and fixed

| Defect | Found by | Fix |
|---|---|---|
| OTP attempt counter rolled back with the failing request (unlimited guesses) | `test_otp_attempt_limit` | Errors raised after the counter commit; consent verifies OTP outside its transaction |
| Access-denied security events lost when the request transaction rolled back | `test_denied_event_survives_rollback` | Security events written on a separate DB connection |
| Roles missing after transactional test flush | concurrency test | `seed_reference_data` re-seeds roles |
| `collectstatic` failed on missing source maps in vendored JS/CSS | CI dry-run | Source-map comments removed |
| Home page 500 with DEBUG off (manifest missing) | load test | `collectstatic` before serving; documented |

## Smoke checks
* `test_every_page_every_role` logs in as each demo role and opens every navigation page (no 500 responses).
* `run_demo_scenario` (PKR 30,000 rent, 60,000 deposit, 12 months, 30 days notice, 10 % increase) is the same
  code path the test fixtures use (`apps/core/scenario.py`), so the suite exercises it on every run.
