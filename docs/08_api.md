# 19. REST API documentation

* **Base URL:** `https://<host>/api/v1/`
* **Interactive docs:** `/api/v1/docs/` (Swagger UI), schema at `/api/v1/schema/` (OpenAPI 3).
* **Static copies:** [api/openapi.json](api/openapi.json), [api/PakRent_Verify.postman_collection.json](api/PakRent_Verify.postman_collection.json) (43 requests; regenerate with `python scripts/generate_postman.py`).
* **Format:** JSON, UTF-8. Dates ISO 8601. Money as decimal strings (`"30000.00"`). IDs are UUIDs.

## Authentication

1. `POST /auth/login/` `{email, password}`
   * `200` → `{access, refresh, user}` (normal users)
   * `202` → `{mfa_required: true, mfa_token}` for roles that need MFA. Then `POST /auth/verify-otp/`
     `{purpose: "login_mfa", mfa_token, code}` → `{access, refresh}`. In DEMO_MODE with fictional accounts only, the
     response also contains `demo_code`.
2. Send `Authorization: Bearer <access>` on every call. Access tokens live 15 minutes.
3. `POST /auth/token/refresh/` `{refresh}` → new pair (rotation; old refresh token blacklisted).
4. `POST /auth/logout/` `{refresh}` blacklists it.

Tokens of suspended, inactive or locked accounts are refused even before they expire.

## Errors

Every error has the same shape:

```json
{"error": {"code": "unit_conflict", "message": "This unit already has an active exclusive tenancy.", "details": {}}}
```

| HTTP | Meaning |
|---|---|
| 400 | validation or business rule (`code` explains) |
| 401 | missing/expired token |
| 403 | authenticated but not allowed (also recorded in the audit log) |
| 404 | not found **or not visible to you** (no existence leak) |
| 429 | throttled — honour `Retry-After` |

## Idempotency

Critical POSTs (create agreement, consent, submit, decisions, renew, terminate) accept an `Idempotency-Key` header
(≤80 chars, unique per user and endpoint). Repeating the key replays the stored response with header
`Idempotent-Replay: true` and does not repeat the action. Mobile clients should always send one.

## Throttling (defaults, configurable)

| Scope | Rate |
|---|---|
| anonymous | 60/min (`API_RATE_ANON`) |
| authenticated user | 300/min (`API_RATE_USER`) |
| auth endpoints | 10/min |
| OTP | 10/min |
| public verify | 30/min |
| consent | 20/min |

## Endpoints

| Method & path | Who | Purpose |
|---|---|---|
| POST `auth/register/` | anyone | create account (201 with profile; then log in; e-mail and mobile still unverified) |
| POST `auth/login/` | anyone | password login (→ MFA step if required) |
| POST `auth/logout/` | user | blacklist refresh token |
| POST `auth/token/refresh/` | user | rotate tokens |
| POST `auth/verify-email/` | anyone | confirm signed e-mail token |
| POST `auth/verify-otp/` | anyone/user | `login_mfa` exchange, or `mobile` send/confirm |
| POST `auth/password-reset/` | anyone | `{email}` → always 202 (no account enumeration); `{uid, token, new_password}` sets the password |
| GET/PATCH `profile/` | user | own profile (mobile masked) |
| GET/POST `profile/identity-verification/` | user | identity status / submit details + CNIC images (multipart) |
| GET/POST `properties/` | landlord, dealer | list / create property |
| GET/PATCH `properties/{id}/` | owner | detail / update |
| GET/POST `properties/{id}/units/` | owner | list / add unit |
| POST `properties/{id}/verification/` | owner | submit ownership evidence for review |
| GET/POST `agreements/` | parties | list (filter `status`, search) / create draft with terms |
| GET/PATCH `agreements/{id}/` | parties | detail incl. current version, hash / update draft terms |
| POST `agreements/{id}/invite/` | landlord, dealer | invite tenant (token sent by e-mail, never returned) |
| POST `agreements/{id}/accept/` | invited tenant | accept invitation (`token`) or accept locked terms |
| POST `agreements/{id}/request-correction/` | tenant | request change with note |
| POST `agreements/{id}/consent/` | signatory party | `{"send_code": true}` then `{version_id, content_hash, code, typed_signature, accept_statement: true}` |
| POST `agreements/{id}/submit/` | landlord, dealer | DRAFT → send for review; PARTIES_CONFIRMED → submit application |
| GET `agreements/{id}/versions/` | parties | version history with hashes |
| GET `agreements/{id}/document/` | parties, officers | generated documents + short-lived download URLs |
| POST `agreements/{id}/renew/` | party | propose renewal |
| POST `agreements/{id}/terminate/` | party | request termination |
| GET `documents/download/{token}/` | holder of token | download (token bound to user, expires) |
| GET `verification/requests/` | legal officer | queue in assigned districts |
| GET `verification/requests/{id}/` | legal officer | detail |
| POST `verification/requests/{id}/decision/` | legal officer | APPROVE / REJECT / CORRECTION + reason |
| GET `verify/{token}/` | anyone | public status of a document (no personal data) |
| GET `registrations/` | police officer | applications for assigned stations |
| GET `registrations/{id}/` | police officer | detail |
| POST `registrations/{id}/request-correction/` | police officer | send back with reason |
| POST `registrations/{id}/decision/` | police officer | APPROVE / REJECT (+ reference) |
| GET `notifications/` | user | own notifications |
| POST `notifications/{id}/read/` | user | mark read |
| GET `dashboard/summary/` | user | role-specific counters |
| GET `dashboard/statistics/` | admins | district/provincial statistics |

## Example: full flow with curl

```bash
BASE=http://localhost:8000/api/v1
TOKEN=$(curl -s -X POST $BASE/auth/login/ -H 'Content-Type: application/json' \
  -d '{"email":"landlord@demo.pakrent.invalid","password":"<from seed output>"}' | python -c 'import sys,json;print(json.load(sys.stdin)["access"])')
curl -s $BASE/agreements/ -H "Authorization: Bearer $TOKEN"
curl -s -X POST $BASE/agreements/<id>/consent/ -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: 6f1c...' -d '{"send_code": true}'
```

The end-to-end API flow (register → property → agreement → invite → accept → consent → submit → legal → police →
document → verify) is exercised by `tests/test_api_flow.py`.
