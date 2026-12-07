# Changelog

All notable changes. Format based on Keep a Changelog; versions follow SemVer.

## [0.1.0] — 2026-12-07 — first demonstration release

### Added
- Accounts with e-mail and mobile verification, Argon2 passwords, lockout, OTP MFA for privileged roles, role requests and approvals, suspension and session revocation.
- Identity verification with encrypted CNICs; manual, mock (demo only) and disabled NADRA providers.
- Properties with multiple units, ownership evidence and verification; automatic police-station routing from tehsil + area.
- Ten-step agreement wizard, versioning with SHA-256 of canonical JSON, invitations, corrections, references and witnesses, state machine with 15 states.
- OTP consent bound to the version hash; consent invalidation on change.
- Legal review (identity, property, agreement, disputed terminations) and simulated/manual police registration scoped by jurisdiction.
- English and Urdu PDFs with QR code, hashes and the demonstration disclaimer; public verification by QR token and by file hash.
- Renewal (linked new agreement), termination (mutual/disputed), payment schedule and records.
- In-app, e-mail and SMS-provider notifications; daily job for activation, expiry, 30/15/7/0-day reminders, registration deadlines and signed audit checkpoints.
- Hash-chained append-only audit log, security events, admin panels for district, provincial and system administrators.
- REST API `/api/v1` with JWT, idempotency keys, throttling, OpenAPI/Swagger, Postman collection.
- Docker, docker-compose (PostgreSQL + MinIO), Render blueprint, Railway guide, GitHub Actions CI.
- Backup/restore scripts, load-test script, demo data and end-to-end demo scenario.
- 139 automated tests; documentation set in `docs/`.

### Security
- Fixed during development: OTP attempt counter could be rolled back on failure; access-denied events could be lost on rollback (see ARCHITECTURE_DECISIONS ADR-009, ADR-010).
