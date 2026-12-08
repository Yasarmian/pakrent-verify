# PakRent Verify

**One Platform. Every Rental Agreement. Secure, Transparent and Verifiable.**

A Django 5.2 + PostgreSQL platform for preparing, confirming, reviewing and verifying residential and commercial
rental agreements, piloted for **Abbottabad, Khyber Pakhtunkhwa** and designed to extend to other districts and
provinces.

> ⚠️ **Demonstration system.** Identity (NADRA) and police registration integrations are **mock or disabled**.
> Every generated PDF says "DEMONSTRATION DOCUMENT — NOT AN OFFICIAL GOVERNMENT REGISTRATION CERTIFICATE".
> All bundled data is fictional. Using the platform does not by itself satisfy the KP Restriction of Rented
> Buildings (Security) Act 2014 — see [docs/10_legal_traceability_matrix.md](docs/10_legal_traceability_matrix.md).

## What it does

* Eight roles: landlord, tenant, property dealer, legal officer, police officer, district / provincial / system administrator.
* Registration with e-mail and SMS verification, OTP MFA for officers and admins, JWT for mobile apps.
* Properties with units; police station routed automatically from tehsil and area.
* Agreement wizard → tenant invitation → review/correction → **consent bound to the exact version hash with an OTP** → legal review → police registration (simulated) → bilingual PDF with QR.
* Public verification by QR or PDF upload, showing status only, never personal data.
* Renewal, termination, rent payment records, reminders at 30/15/7/0 days, dashboards, Urdu UI, hash-chained audit log.
* REST API under `/api/v1/` with Swagger at `/api/v1/docs/`.

## Quick start

**Windows:** follow [RUN_ON_WINDOWS.md](RUN_ON_WINDOWS.md) (Docker Desktop or Python + PostgreSQL).

**Linux/macOS** (PostgreSQL installed):

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/setup_local.py      # .env with random keys, database, demo accounts, demo scenario
python manage.py runserver         # http://127.0.0.1:8000 - logins in demo_credentials.txt
```

**Docker:** `python scripts/setup_local.py --docker && docker compose up --build`, then
`docker compose exec web python manage.py seed_demo_accounts`.

The demo scenario is the reference case (PKR 30,000 monthly rent, PKR 60,000 deposit, 12 months, 30 days' notice,
10 % yearly increase) run end to end with fictional accounts. More: [docs/13_deployment.md](docs/13_deployment.md).

## Tests

```bash
pytest --cov=apps --cov=integrations
```

Latest run (2026-12-08): 140 passed; 81 % line coverage overall, 89 % on critical logic modules. Details and the
mapping of the 29 required scenarios: [docs/12_testing.md](docs/12_testing.md). Load test: [docs/PERFORMANCE.md](docs/PERFORMANCE.md).

## Layout

```
apps/            domain apps (accounts, identities, properties, jurisdictions, agreements, consents,
                 verification, registrations, documents, payments, notifications, audit, dashboards,
                 admin_panel, api, core)
integrations/    provider interfaces: identity, police, sms, email, storage scanner, signatures, payments
config/          settings (base, development, testing, production), urls
templates/ static/ locale/
scripts/         backup/restore, load test, docs generators, start script
docs/            full documentation set - start at docs/README.md
```

## Documentation

[docs/README.md](docs/README.md) indexes the complete set: proposal, SRS, use cases, architecture and DFDs, database
schema, UML, API, traceability, security and threat model, testing, deployment, manuals, maintenance, mobile guide,
legal matrix. Decisions: [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md). Progress: [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md).

## Security

Never commit `.env` or real keys. Report vulnerabilities privately to the maintainers. See
[docs/11_security.md](docs/11_security.md).
