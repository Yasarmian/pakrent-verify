# 21–22. Security architecture and threat model

> This page describes controls that are implemented and tested in this code base. It is **not** a certification.
> A production launch needs an independent penetration test and a data-protection review.

## 21. Security architecture

```mermaid
flowchart LR
  subgraph Edge
    TLS[HTTPS only, HSTS 1y] --> H[Security headers: strict CSP, frame-ancestors none, nosniff, Referrer-Policy, COOP, Permissions-Policy]
  end
  subgraph Identity
    PW[Argon2 passwords + Django validators] --> LK[Lockout: 5 failures → 15 min]
    LK --> MFA[OTP MFA for legal, police, admin roles]
    MFA --> SES[Session: HttpOnly, SameSite=Lax, Secure, 8 h max, 30 min idle]
    PW --> JWT[JWT 15 min access / 7 d rotating refresh + blacklist; stateful user checks]
  end
  subgraph Authorisation
    RBAC[8 roles, approval workflow] --> REL[Relation checks: party / dealer / landlord]
    REL --> JUR[Jurisdiction scoping: district / station assignments]
    JUR --> DEN[Denials → audit + security event]
  end
  subgraph Data
    ENC[Fernet encryption of CNIC numbers] --- HM[HMAC lookup hashes with pepper]
    HASH[SHA-256 of canonical JSON per version; SHA-256 of every file] --- AUD[Hash-chained append-only audit + HMAC-signed checkpoints]
    STO[Private object storage, SSE, 5-min presigned URLs, user-bound download tokens]
  end
  Edge --> Identity --> Authorisation --> Data
```

### Controls by area

| Area | Control | Where | Test |
|---|---|---|---|
| Passwords | Argon2id, min length + common/numeric/similarity validators | settings `PASSWORD_HASHERS`, `AUTH_PASSWORD_VALIDATORS` | `test_weak_password_rejected` |
| Brute force | Lockout after 5 failures for 15 min; throttles on auth (10/min) and OTP (10/min) | `accounts.services.check_credentials` | `test_lockout_after_failures` |
| OTP | 6 digits, stored as HMAC, 5 min TTL, 5 attempts, single use, bound to purpose and (for consent) to the version hash; attempt counts survive errors | `accounts.services.issue_otp/verify_otp` | `test_otp_*` |
| MFA | Required for LEGAL_OFFICER, POLICE_OFFICER and admin roles; granting such a role forces MFA | `needs_mfa` | `test_privileged_login_requires_mfa`, `test_privileged_approval_forces_mfa` |
| Privilege escalation | Admin roles cannot be self-registered or requested; nobody can grant SYSTEM_ADMIN via UI; admins cannot grant to themselves; district admins only grant within scope | `accounts.services._actor_can_grant` | `test_cannot_self_register_as_admin`, `test_nobody_can_grant_system_admin`, … |
| Session revocation | Suspension signs the user out everywhere; JWTs of suspended users refused | `revoke_all_sessions`, `StatefulJWTAuthentication` | `test_suspended_user_is_signed_out`, `test_api_suspended_token_rejected` |
| IDOR | Every object access goes through `relation_or_403` or a scoped queryset; 404 for invisible objects in API | services, `apps/api/permissions.py` | `test_authz.py` (15 tests) |
| Jurisdiction | Police see only their station; legal officers only their districts; officers cannot review themselves | `jurisdictions.services`, `verification.services._assert_reviewer` | `test_other_station_cannot_view_or_decide`, `test_party_cannot_be_their_own_legal_reviewer` |
| CSRF / XSS | Django CSRF on all forms; auto-escaping templates; CSP without `unsafe-inline` (no inline JS/CSS anywhere) | middleware, templates | `test_csrf_enforced`, `test_public_pages_render_with_security_headers` |
| Uploads | Size ≤5 MB, magic-byte sniffing (JPEG/PNG/PDF only), PDF active-content and EICAR detection, optional ClamAV, image re-encoding strips EXIF/GPS, random storage names, quarantined files never served | `documents.services`, `integrations/storage/scanner.py` | `test_uploads.py` |
| Downloads | Short-lived, user-bound tokens; `Cache-Control: no-store`; `Content-Disposition: attachment` | `documents.views.serve_document` | `test_download_token_is_user_bound` |
| PII | CNIC encrypted at rest, shown masked (`*****-*******-3`); public verification shows no names, CNICs, addresses; audit metadata is scrubbed of sensitive keys; IPs stored truncated (IPv4 /24, IPv6 /48) | `core.crypto`, `audit.services._sanitize` | `test_cnic_encrypted_at_rest`, `test_public_verification_hides_sensitive_data`, `test_sensitive_metadata_dropped` |
| Integrity | Locked versions immutable; consent tied to hash; finalised PDFs immutable; PDF tampering detected by hash | agreements, consents, documents | `test_modified_agreement_invalidates_consent`, `test_modified_pdf_fails_integrity_check`, `test_finalized_documents_immutable` |
| Audit | Append-only (DB trigger blocks UPDATE/DELETE), each entry hashes the previous; signed checkpoints; denials recorded on a separate connection so they survive rollback | `audit` app, migrations | `test_audit.py`, `test_security_events.py` |
| Concurrency | `SELECT … FOR UPDATE` on agreement and unit; partial unique index prevents two active exclusive tenancies | `activate_agreement`, migrations | `test_concurrent_activation_is_safe`, `test_database_index_blocks_second_active` |
| Replay | Idempotency keys on critical API POSTs | `core.api.idempotent` | API flow test |
| Admin surface | Django admin at a configurable path, only superuser + SYSTEM_ADMIN + MFA session | `core.admin_site.harden` | `test_django_admin_requires_mfa_superuser` |
| Secrets | All keys from environment; production refuses to start without them, without private storage, or with the console SMS provider outside demo mode | `config/settings/production.py` | CI `check --deploy` |
| Honesty | Mock providers inactive outside DEMO_MODE; NADRA provider disabled; demo accounts cannot receive official references | `integrations/*` | `test_nadra_provider_disabled`, `test_mock_provider_inactive_outside_demo`, `test_demo_mode_refuses_official_reference` |

## 22. Threat model (STRIDE)

Assets: identity data (CNIC numbers and images), agreement content and consent evidence, official decisions,
generated documents, audit log, credentials and keys.

| # | Threat | STRIDE | Likelihood | Impact | Mitigation | Residual risk |
|---|---|---|---|---|---|---|
| T1 | Attacker logs in as an officer with a leaked password | S | Medium | High | MFA mandatory, lockout, session idle timeout, login security events | SIM-swap of SMS OTP — move officers to TOTP/FIDO2 (future) |
| T2 | Landlord changes rent after tenant consented | T | Medium | High | Version locking + hash-bound consent; any edit creates a new version and invalidates consents | None identified |
| T3 | Forged PDF presented to a third party | T/S | High | High | QR verification page and file-hash check; demonstration label | A photocopy cannot be hashed; verifier must scan the QR |
| T4 | Tenant denies having consented | R | Medium | Medium | Consent record: version hash, OTP verification, typed signature, time, IP prefix, user agent, receipt number, audit entry | Legal weight of OTP consent untested (Legal matrix) |
| T5 | Officer views agreements outside jurisdiction | I | Medium | High | Station/district scoped querysets; denials logged | Misconfigured assignments — admin review of assignments |
| T6 | IDOR on documents via guessed IDs | I | Medium | High | UUIDs + relation checks + user-bound download tokens | — |
| T7 | Malicious upload (malware, PDF JavaScript) | T/E | Medium | High | Sniffing, scanner, quarantine, no inline serving | Heuristic scanner is limited; enable ClamAV in production |
| T8 | OTP brute force | S | Medium | High | 5 attempts per challenge, persisted even on failure; throttles | — |
| T9 | Privilege escalation via role request | E | Low | High | Admin roles not requestable; approval scoped by admin level | Compromised system admin — keep few, MFA, audit |
| T10 | Audit tampering by DB admin | T/R | Low | High | DB trigger, hash chain, signed checkpoints with key outside DB | A DB superuser could disable the trigger: checkpoints exported off-site would reveal it |
| T11 | Denial of service | D | Medium | Medium | Throttling, upload size limits, gunicorn timeouts, platform rate limiting | No WAF in the reference deployment |
| T12 | Data breach of database backup | I | Low | High | CNIC encrypted with a key not stored in the DB; backups `umask 077`; manifest | Backup storage must be encrypted by the operator |
| T13 | Simulated decision mistaken for official registration | S | Medium | High | `is_simulated` flag, labels in UI, PDF and public status; DEMO disclaimer on every PDF | Users may ignore labels — training |
| T14 | Secrets committed to the repository | I | Low | High | `.env` git-ignored; `.env.example` only; Render `generateValue`/`sync:false` | — |
| T15 | Race: two tenancies activated for one unit | T | Low | Medium | Row locks + partial unique index | — |

## Incident response (summary)

1. Detect: security events dashboard (`/admin-panel/security/`), failed audit-chain verification, error alerts.
2. Contain: suspend the account (revokes all sessions), rotate affected keys, disable the provider.
3. Investigate: audit trail filtered by actor/target, correlation IDs in logs.
4. Recover: restore from backup (docs/13_deployment.md §Backup), verify chain and manifest.
5. Report: inform affected users and authorities as the law and the deployment agreement require.
