# Architecture decision records

Each record: context → decision → consequences. Decisions were taken without asking for approval, as the brief
requested for routine technical choices, and are recorded here so they can be revisited.

## ADR-001 Modular monolith with service layer
**Context:** one small team, many tightly linked workflows, web and API must behave identically.
**Decision:** one Django project with domain apps; all business rules in `services.py`/`lifecycle.py`; views and API are thin.
**Consequences:** simple deployment and transactions; rules tested once for both channels. Splitting into services later is possible along app boundaries.

## ADR-002 One canonical PDF per finalised version
**Context:** separate "agreement", "certificate" and "receipt" PDFs could disagree.
**Decision:** a single final agreement PDF per version and language contains the terms, consent records, legal and police decision rows, hashes and QR. Registration and termination acknowledgements are separate, smaller documents. Generated documents are immutable (DB trigger); status changes are tracked on the record, not by editing the file.
**Consequences:** one hash to verify; status (active/terminated/superseded) is read live from the verification page.

## ADR-003 Renewal creates a new linked agreement
**Context:** editing an active agreement would break the hash and the consent evidence.
**Decision:** an accepted renewal creates a new `RentalAgreement` with `renewal_of` pointing to the old one; it goes through consent and review again; the old one expires when the new one activates.
**Consequences:** full history; renewals take as long as a new application.

## ADR-004 CNIC encrypted, hashed and masked
**Decision:** Fernet encryption at rest, HMAC-with-pepper hash for duplicate detection, last digit for masking; never shown in full in UI, API, PDFs or public pages.
**Consequences:** keys must be backed up separately; key rotation requires a migration (docs/16_maintenance.md).

## ADR-005 Unified StoredDocument for all uploads
**Decision:** one model for identity images, ownership evidence, agreement attachments and professional proofs, with category, SHA-256, scan status, versioning (`supersedes`) and owner foreign keys.
**Consequences:** one upload pipeline (sniff, scan, sanitise), one download path with authorisation, one retention policy.

## ADR-006 Property dealers cannot consent
**Context:** the agreement binds landlord and tenant personally; KP Act s.3 requires the parties' agreement.
**Decision:** dealers can prepare, invite and submit for a named landlord, but `_check_can_consent` accepts only signatory parties of the agreement, which a dealer never is.
**Consequences:** landlords must confirm personally (a few minutes on a phone).

## ADR-007 Legal officers review identity and property evidence
**Context:** NADRA verification is not available; someone accountable must check documents.
**Decision:** identity and property verification requests are queued to legal officers of the district (manual provider), in addition to agreement review. Officers cannot review themselves or agreements they are party to.

## ADR-008 Hash-chained audit log with signed checkpoints
**Decision:** every entry stores `prev_hash` and `entry_hash`; a DB trigger forbids UPDATE/DELETE; the daily job writes an HMAC-signed checkpoint with a key that is not in the database.
**Consequences:** tampering is detectable (not preventable) by anyone holding the checkpoint key.

## ADR-009 Security events on a separate database connection
**Context:** an access-denied event recorded inside a request transaction was rolled back with it.
**Decision:** `security_event()` writes through the `side` DB alias (same database, separate connection), falling back to the default connection on error. Disabled in the test settings except for the dedicated test.

## ADR-010 OTP verified before the consent transaction
**Context:** OTP attempt counts must persist even when the consent fails; the version could change between OTP issue and use.
**Decision:** `give_consent` verifies the OTP first (its own commit), then the atomic `_record_consent` locks the agreement and re-checks that the challenge's context hash equals the current version hash.

## ADR-011 Demo OTP shown on screen only for fictional accounts in DEMO_MODE
**Decision:** codes appear in the UI/API (`demo_code`) only when DEMO_MODE is on **and** the account is flagged `is_demo_account`. Production refuses the console SMS provider when DEMO_MODE is off.

## ADR-012 Notice period is informational
**Context:** the KP Act does not prescribe a notice period, and enforcing one in software would decide a legal question.
**Decision:** the notice period is recorded and printed; termination requests validate dates and require a reason but do not block early termination. Disputes go to a legal officer.

## ADR-013 Government integrations behind providers, disabled by default
**Decision:** identity (`manual`, `mock`, `nadra`-disabled) and police (`mock`, `manual`, `official`-disabled) providers selected by environment variable. Mock providers refuse to work outside DEMO_MODE; every simulated result carries `is_simulated=True` and is labelled everywhere.

## ADR-014 Jurisdiction as data
**Decision:** provinces, districts, tehsils, stations, area mappings, officer assignments and versioned policies are database records; the Abbottabad set is seeded and flagged `is_demo_data`.
**Consequences:** expansion to other districts/provinces needs no code change, only verified data and policy.

## ADR-015 Strict CSP without inline code
**Decision:** no inline `<script>` or `style` attributes; chart data via `json_script`; vendored Bootstrap/Chart.js served locally.
**Consequences:** XSS impact strongly reduced; templates must follow the rule (enforced by review and header tests).

## ADR-016 JWT with stateful checks for the API
**Decision:** SimpleJWT with 15-minute access tokens, rotating refresh tokens and blacklist; a custom authentication class rejects tokens of suspended, inactive or locked users.

## ADR-017 PostgreSQL only
**Decision:** rely on row locks, partial unique indexes and triggers; SQLite unsupported.
**Consequences:** tests require PostgreSQL (CI uses a service container).
