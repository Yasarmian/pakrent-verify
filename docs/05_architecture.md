# 10–13. System architecture, context diagram, data flow diagrams, deployment

## 10. Architecture overview

A modular monolith: one Django project split into domain apps. Business rules live in each app's `services.py`
(or `lifecycle.py`, `jobs.py`); web views (`views.py`) and the REST API (`apps/api/views.py`) are thin adapters
that call the same services, so behaviour is identical on both channels. External systems sit behind provider
interfaces in `integrations/`, selected by environment variables.

```mermaid
flowchart TB
  subgraph Clients
    B[Browser - Bootstrap 5, EN/UR]
    M[Future Flutter apps]
    Q[QR scanner / public]
  end
  subgraph Web tier [Gunicorn + Django 5.2]
    MW[Middleware: security headers/CSP, correlation id, locale, session, CSRF, admin hardening]
    V[Web views + templates]
    API[DRF /api/v1 + JWT + throttling + OpenAPI]
    subgraph Domain services
      ACC[accounts] --- IDN[identities] --- PROP[properties] --- JUR[jurisdictions]
      AGR[agreements] --- CON[consents] --- VER[verification] --- REG[registrations]
      DOC[documents] --- PAY[payments] --- NOT[notifications] --- AUD[audit] --- DSH[dashboards]
    end
  end
  subgraph Integrations
    IP[Identity: manual / mock / NADRA-disabled]
    PP[Police: mock / manual / official-disabled]
    SMS[SMS: console / disabled]
    EM[E-mail SMTP]
    SC[Scanner: heuristic / ClamAV]
    SIG[Digital signature: not configured]
  end
  DB[(PostgreSQL 16)]
  OS[(Private object storage S3/MinIO)]
  CRON[[Daily job: run_scheduled_jobs]]
  B --> MW --> V
  M --> MW --> API
  Q --> MW
  V --> ACC
  API --> ACC
  Domain services --> DB
  DOC --> OS
  Domain services --> Integrations
  CRON --> AGR
```

**Apps and responsibilities**

| App | Responsibility |
|---|---|
| core | crypto (Fernet, HMAC, SHA-256, canonical JSON), validators, middleware, demo data, admin hardening, DB router |
| accounts | users, roles, role requests, OTP, MFA, lockout, sessions |
| identities | identity records (encrypted CNIC), provider dispatch |
| properties | properties, units, ownership documents |
| jurisdictions | provinces, districts, tehsils, stations, area mappings, officer assignments, policies |
| agreements | agreements, versions, parties, invitations, witnesses, templates, renewal, termination, scheduled jobs |
| consents | OTP-bound consent per version hash |
| verification | legal review of identity, property and agreement |
| registrations | police registration requests and decisions |
| documents | uploads (sniffing, scanning, sanitising), stored documents, PDF generation, QR verify |
| payments | schedule, payment records, acknowledgement |
| notifications | in-app/e-mail/SMS notifications, bilingual templates |
| audit | hash-chained audit log, security events, signed checkpoints |
| dashboards, admin_panel, api | presentation and administration; REST API |

## 11. Context diagram

```mermaid
flowchart LR
  L[Landlord / Dealer] -- terms, property, consent --> S((PakRent Verify))
  T[Tenant] -- acceptance, consent, payments --> S
  S -- invitations, PDFs, reminders --> L & T
  LO[Legal officer] -- decisions --> S
  S -- review queue --> LO
  P[Police station] -- registration decision --> S
  S -- applications in jurisdiction --> P
  A[Administrators] -- config, policies --> S
  S -- statistics, audit --> A
  PUB[Public] -- QR token / PDF --> S
  S -- authenticity & status only --> PUB
  S -. disabled until authorised .- NADRA[NADRA]
  S -- OTP SMS / e-mail --> GW[SMS & e-mail gateways]
```

## 12. Data flow diagrams

### DFD level 0

```mermaid
flowchart LR
  U[Parties] -->|registration, identity| P1((1 Manage accounts & identity))
  U -->|property data| P2((2 Manage properties))
  U -->|terms, consent| P3((3 Prepare & confirm agreement))
  P3 -->|application| P4((4 Review & register))
  LO[Legal officer] --> P4
  PO[Police officer] --> P4
  P4 -->|approved| P5((5 Generate & verify documents))
  PUB[Public] -->|token/PDF| P5
  P1 --- D1[(D1 Users & identities)]
  P2 --- D2[(D2 Properties & jurisdictions)]
  P3 --- D3[(D3 Agreements, versions, consents)]
  P4 --- D4[(D4 Reviews & registrations)]
  P5 --- D5[(D5 Stored documents)]
  P1 & P2 & P3 & P4 & P5 --> D6[(D6 Audit log)]
```

### DFD level 1 — process 3 "Prepare & confirm agreement"

```mermaid
flowchart TB
  L[Landlord] -->|unit, terms| P31((3.1 Create draft & version))
  P31 --> D3a[(Agreements)] & D3b[(Versions)]
  L -->|tenant e-mail| P32((3.2 Invite tenant))
  P32 -->|hashed token| D3c[(Invitations)]
  P32 -->|link| T[Tenant]
  T -->|accept / correction| P33((3.3 Lock & review version))
  P33 -->|canonical JSON + SHA-256| D3b
  T & L -->|OTP + typed signature| P34((3.4 Record consent))
  P34 -->|OTP bound to hash| OTP[(OTP challenges)]
  P34 --> D3d[(Consents)]
  P34 -->|all consented| P35((3.5 Submit & route))
  P35 -->|district, station| D2[(Jurisdictions)]
  P35 --> Q[Legal / police queues]
```

### DFD level 1 — process 5 "Generate & verify documents"

```mermaid
flowchart TB
  A[Approved agreement] --> P51((5.1 Render PDF EN/UR + QR))
  P51 -->|bytes + SHA-256| OS[(Object storage)]
  P51 --> D5[(StoredDocument + GeneratedDocument)]
  PUB[Public] -->|QR token| P52((5.2 Lookup token))
  PUB -->|PDF upload| P53((5.3 Hash compare))
  P52 & P53 --> D5
  P52 & P53 -->|status only| PUB
```

## 13. Deployment architecture

```mermaid
flowchart LR
  user[Users] -->|HTTPS| LB[Platform TLS / load balancer]
  LB --> W1[web: gunicorn + Django<br/>WhiteNoise static]
  W1 --> PG[(Managed PostgreSQL)]
  W1 --> S3[(Private S3-compatible bucket)]
  W1 --> SMTP[SMTP]
  W1 --> SMSGW[SMS gateway - future]
  CR[Cron: run_scheduled_jobs daily] --> PG
  BK[Backup: pg_dump + media tar + manifest] --> PG & S3
```

Details and commands: [13_deployment.md](13_deployment.md).
