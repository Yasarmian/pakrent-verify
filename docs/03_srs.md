# 6–8. Software Requirements Specification, stakeholder analysis

## 6. Stakeholder analysis

| Stakeholder | Role code | Interest | Influence | Main needs |
|---|---|---|---|---|
| Landlord | `LANDLORD` | High | High | Fast, low-cost agreement and police information; proof of compliance; rent records |
| Tenant | `TENANT` | High | Medium | Fair, readable terms; proof of tenancy; protection from altered documents |
| Property dealer | `PROPERTY_DEALER` | Medium | Medium | Prepare agreements for clients; track portfolio. **Cannot consent for a party** |
| Legal / notary officer | `LEGAL_OFFICER` | Medium | High | Review queue, identity/property checks, clear reasons for decisions |
| Police officer | `POLICE_OFFICER` | High | High | Applications for *their* station only, searchable records, correction requests |
| District administrator | `DISTRICT_ADMIN` | Medium | High | Stations, area mappings, staff assignments, district statistics |
| Provincial administrator | `PROVINCIAL_ADMIN` | Medium | High | Policies, templates, district admins, provincial statistics |
| System administrator | `SYSTEM_ADMIN` | Low | High | Users, roles, settings, security events, audit verification |
| Public / third parties | — | Low | Low | Check a document's authenticity by QR without seeing private data |
| NADRA, police IT (future) | — | — | High | Authorised integration under formal agreement (not implemented) |

## 7. Functional requirements

| ID | Requirement |
|---|---|
| FR-01 | Users register with name, e-mail, mobile and password, accept terms, and verify e-mail (signed link) and mobile (OTP). |
| FR-02 | Login with lockout after repeated failures; OTP-based MFA mandatory for legal, police and admin roles. |
| FR-03 | Users request roles; professional roles require approval by an authorised administrator. Admins grant, revoke and suspend. |
| FR-04 | Users submit identity details (CNIC stored encrypted, shown masked) and CNIC front/back images; a provider (manual / mock / disabled NADRA) or a legal officer decides. |
| FR-05 | Landlords (or dealers on their behalf) create properties with full address, tehsil and area, and one or more rentable units; ownership documents can be uploaded and submitted for verification. |
| FR-06 | The police station is assigned automatically from tehsil + area mapping; admins can correct it. |
| FR-07 | A 10-step wizard captures unit, parties, terms (rent, deposit, dates, notice, increase, utilities, use, clauses), references/witnesses, and review. |
| FR-08 | Every content change creates a new **version**; a locked version has an immutable canonical JSON and SHA-256 hash. |
| FR-09 | Tenants are invited by single-use expiring link; they accept, decline, or request corrections. |
| FR-10 | Each signatory consents to a specific version hash with a typed signature and an OTP bound to that hash. Any change invalidates prior consents. |
| FR-11 | When all parties consent, the application goes to legal review (if the policy requires), then to the routed police station. |
| FR-12 | Legal and police officers approve, reject or request correction with a mandatory reason. Officers see only their jurisdiction. |
| FR-13 | Final PDFs (English or Urdu) are generated once, with QR code, hashes, consent and decision records and the demonstration disclaimer. |
| FR-14 | Public verification by QR token or by uploading a PDF (hash check) shows only status and non-identifying facts. |
| FR-15 | Active agreements can be renewed (creating a linked new agreement) or terminated (mutual or disputed). |
| FR-16 | A monthly payment schedule is generated; tenants record payments, landlords acknowledge. |
| FR-17 | Notifications are sent in-app and by e-mail/SMS; expiry reminders at 30/15/7/0 days; registration-deadline reminders. |
| FR-18 | Every significant action is recorded in an append-only, hash-chained audit log; admins can verify the chain. |
| FR-19 | Role-specific dashboards with counts and charts. |
| FR-20 | English and Urdu user interface with RTL layout. |
| FR-21 | REST API `/api/v1` with JWT for every user-facing function; OpenAPI and Swagger UI. |
| FR-22 | Demo mode seeds fictional accounts and runs the reference scenario end to end. |

## 8. Non-functional requirements

| ID | Category | Requirement | How it is met / evidence |
|---|---|---|---|
| NFR-01 | Security | OWASP Top 10 / ASVS L2-aligned controls | docs/11_security.md |
| NFR-02 | Privacy | CNIC and sensitive fields encrypted at rest; lookups by keyed HMAC; masking in UI and API | `apps/core/crypto.py`, tests in test_services.py |
| NFR-03 | Integrity | Version and document hashes; hash-chained audit with signed checkpoints | test_audit.py |
| NFR-04 | Availability | Stateless web tier, managed PostgreSQL, object storage | docs/13_deployment.md |
| NFR-05 | Performance | Measured: ≈350 req/s, agreements-API p95 45 ms at 10 clients on 4 vCPU | docs/PERFORMANCE.md. **No concurrent-user capacity is claimed beyond what was measured.** |
| NFR-06 | Usability | Responsive Bootstrap 5 UI, bilingual, accessible forms | templates/ |
| NFR-07 | Maintainability | Business rules in service modules; views thin; providers pluggable | docs/05_architecture.md |
| NFR-08 | Portability | Docker image; Render and Railway configs | Dockerfile, render.yaml |
| NFR-09 | Auditability | Every decision has an actor, timestamp, reason | audit app |
| NFR-10 | Honesty | All simulated integrations labelled; disclaimer on every PDF | test_workflow.py |
| NFR-11 | Scalability (geographic) | Province/district/tehsil/station/policy are data | jurisdictions app |
| NFR-12 | Testability | Automated tests, ≥85% coverage of critical modules | 88% measured (docs/12_testing.md) |
