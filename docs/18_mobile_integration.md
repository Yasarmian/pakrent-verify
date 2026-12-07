# 34. Mobile integration guide (future Flutter apps)

The REST API is the only interface mobile apps need. Everything the web UI can do for landlords, tenants and dealers
is available under `/api/v1/` (see [08_api.md](08_api.md)). Officers' and admins' work is intentionally web-only in
this phase (MFA + jurisdiction checks are enforced on both, but the review UIs are designed for desktop).

## 1. Recommended architecture (Flutter)

```mermaid
flowchart LR
  UI[Screens / widgets] --> SM[State: Riverpod or Bloc]
  SM --> REPO[Repositories]
  REPO --> API[ApiClient: dio + interceptors]
  API -->|HTTPS + Bearer| SRV[/api/v1/]
  REPO --> SEC[flutter_secure_storage: refresh token]
  REPO --> CACHE[Local cache: read-only lists]
```

* Generate a typed client from `docs/api/openapi.json` (`openapi-generator-cli generate -g dart-dio`), or hand-write models.
* Store the **refresh** token only in secure storage (Keychain / Android Keystore). Keep the access token in memory.

## 2. Authentication flow

```mermaid
sequenceDiagram
  participant App
  participant API
  App->>API: POST auth/login {email,password}
  alt 200
    API-->>App: access, refresh
  else 202 mfa_required
    API-->>App: mfa_token
    App->>API: POST auth/verify-otp {purpose: login_mfa, mfa_token, code}
    API-->>App: access, refresh
  end
  App->>API: requests with Bearer access
  API-->>App: 401
  App->>API: POST auth/token/refresh {refresh}
  API-->>App: new access + new refresh (old one blacklisted)
```

* Implement refresh in a single-flight interceptor: when several requests get 401 at once, refresh once and replay.
* If refresh returns 401, clear secure storage and show login (account may be suspended or the token revoked).

## 3. Rules the app must respect

| Topic | Rule |
|---|---|
| Idempotency | Generate a UUID `Idempotency-Key` per user action (not per retry) for consent, submit, create, renew, terminate. Retries after network loss reuse the same key. |
| Consent | Show the full agreement text and the `content_hash` before asking for the OTP. Send the `version_id` and `content_hash` you displayed; the server refuses if the version changed. |
| Errors | Use `error.code` for logic, `error.message` (already localised) for display. |
| Language | Send `Accept-Language: ur` or `en`; messages and PDF language follow it. Use RTL layout for Urdu. |
| Throttling | On 429 wait for `Retry-After`. Do not auto-retry OTP sends. |
| Uploads | `multipart/form-data`; JPEG/PNG/PDF, ≤5 MB; the server sniffs content and strips image metadata. Compress camera photos before upload. |
| Downloads | `GET agreements/{id}/document/` returns short-lived download URLs; fetch immediately, do not store URLs. |
| QR verify | Scanning a PakRent QR opens `https://<host>/verify/agreement/<token>/`. A native scanner can call `GET /api/v1/verify/<token>/` and render the JSON. |
| Privacy | Never log tokens, OTPs or CNICs. Disable screenshots on the consent and identity screens (`FLAG_SECURE`). |
| Pinning | Optional certificate/public-key pinning once the production domain is stable. |

## 4. Push notifications (future)

The notifications app is channel-based (`in-app`, `email`, `sms`). Adding FCM means: a `DeviceToken` model and
`POST /api/v1/devices/` endpoint, plus a push channel in `apps/notifications/services.notify`. Until then, poll
`GET notifications/?is_read=false` on app resume.

## 5. Test accounts

Run `python manage.py seed_demo_accounts --output demo_credentials.txt` on a **demo** server (DEMO_MODE=true). The
accounts are fictional (`*@demo.pakrent.invalid`) and OTP codes are returned in responses as `demo_code` only for
those accounts. Never point a mobile build at a server with demo mode on except for testing. Production settings refuse the console SMS provider when DEMO_MODE is off, so OTP codes never appear in logs there.
