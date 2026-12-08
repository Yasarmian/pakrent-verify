# Development progress

Last updated: 2026-12-08. Status key: ✅ done and tested · ⚠️ done with limitation · ❌ not done (out of scope or blocked).

## Modules

| Area | Status | Notes |
|---|---|---|
| Project setup, settings split, PostgreSQL, env config | ✅ | Python 3.13, Django 5.2.20 |
| Accounts, roles, approvals, suspension | ✅ | 8 roles |
| OTP, MFA, lockout, sessions | ✅ | SMS: console (demo) / disabled only ⚠️ |
| JWT API auth | ✅ | rotation + blacklist + stateful checks |
| Identity verification | ⚠️ | manual + mock; NADRA provider disabled pending authorisation |
| Properties, units, ownership evidence | ✅ | |
| Jurisdictions, routing, assignments, policies | ⚠️ | Abbottabad data is illustrative |
| Agreement wizard, versions, state machine | ✅ | 15 states |
| Consent (hash-bound OTP) | ✅ | |
| Legal review | ✅ | |
| Police registration | ⚠️ | mock / manual; no official integration |
| PDF EN/UR + QR, verify page, hash check | ✅ | |
| Renewal, termination | ✅ | |
| Payments | ⚠️ | records only; no payment collection |
| Notifications, reminders, daily jobs | ✅ | |
| Audit log + checkpoints | ✅ | |
| Dashboards, admin panels | ✅ | |
| Urdu i18n | ⚠️ | 356/1,085 UI strings; agreement content fully bilingual |
| REST API, OpenAPI, Postman | ✅ | 39 routes, 43 Postman requests |
| Docker, compose, Render, Railway, CI | ✅ | not deployed to a live host from this workspace |
| Backup/restore | ✅ | tested automatically |
| Load test | ✅ | single-host measurement only |
| Documentation (33 items + mobile + legal) | ✅ | docs/README.md |

## Verification log

| Date | Check | Result |
|---|---|---|
| 2026-12-07 | `pytest` full suite | 139 passed, 0 failed (95.8 s) |
| 2026-12-07 | Coverage | 81 % overall, 89 % critical modules |
| 2026-12-07 | `migrate` on PostgreSQL 16 | applied; `makemigrations --check` clean |
| 2026-12-07 | `spectacular --validate` | 0 errors, 7 warnings |
| 2026-12-07 | `collectstatic` | OK |
| 2026-12-07 | Load test 10/25/50 clients | ≈350 req/s, 0 errors (docs/PERFORMANCE.md) |
| 2026-12-07 | Smoke test all pages × 9 roles | no 500 responses |
| 2026-12-08 | `pytest` full suite | 140 passed, 0 failed |
| 2026-12-08 | Clean unzip → fresh venv → `setup_local.py` → runserver → browser sign-in as landlord, tenant, legal, police, sysadmin (MFA), public verify, Urdu | all OK; fixed Urdu overflow and demo OTP cooldown |
| 2026-12-08 | Clean copy → `setup_local.py --docker` → `docker compose up` → seed → browser sign-in + PDF download | OK (Linux Docker; not tested on Windows itself) |

## Open items before a real pilot
1. Legal opinion on electronic consent, notarisation and stamp duty (legal matrix open questions).
2. Verified police-station and area data for Abbottabad; MoU with district police.
3. SMS gateway; ClamAV; production object storage; penetration test.
4. Native review of Urdu translations; accessibility audit.
5. Decide data-retention periods.

## Not done
* Repository: github.com/Yasarmian/pakrent-verify (owner to set visibility to private).
* No live deployment.
