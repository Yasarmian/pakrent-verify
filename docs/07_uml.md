# 15–18. Class, sequence, activity and state diagrams

The full entity-relationship diagram and data dictionary are generated from the models in
[06_database_schema.md](06_database_schema.md). This page shows the core domain classes.

## 15. Class diagram (core domain)

```mermaid
classDiagram
  class User { uuid id; email; mobile_number; full_name; is_suspended }
  class UserRole { role; status; decided_by; decided_at }
  class IdentityRecord { document_type; identity_number_enc; identity_number_hash; identity_last_digits; status; provider }
  class Property { reference; complete_address; tehsil; area; police_station; verification_status }
  class PropertyUnit { label; floor; occupancy; allows_shared_tenancy }
  class RentalAgreement { reference; status; legal_status; registration_status; start_date; end_date; policy; renewal_of }
  class AgreementTerms { monthly_rent; security_deposit; notice_period_days; rent_increase_percent }
  class AgreementVersion { version_number; status; content; content_hash; locked_at }
  class AgreementParty { role; status; is_signatory; display_name }
  class AgreementInvitation { email; token_hash; expires_at; status }
  class ConsentRecord { content_hash; typed_signature; ip_prefix; user_agent; receipt_number; is_valid }
  class LegalVerificationRequest { status; reviewer }
  class VerificationDecision { decision; reason }
  class PoliceRegistrationRequest { status; provider; is_simulated; deadline_at; registration_reference }
  class StoredDocument { category; sha256; scan_status; is_current }
  class GeneratedDocument { doc_type; language; sha256; is_demonstration; status }
  class DocumentVerificationToken { token_hash }
  class RentalPaymentRecord { due_date; amount_due; amount_received; status }
  class AuditLog { action; actor; target_type; outcome; prev_hash; entry_hash }
  User "1" --> "*" UserRole
  User "1" --> "0..1" IdentityRecord
  User "1" --> "*" Property : landlord
  Property "1" --> "*" PropertyUnit
  PropertyUnit "1" --> "*" RentalAgreement
  RentalAgreement "1" --> "*" AgreementVersion
  AgreementVersion "1" --> "1" AgreementTerms
  RentalAgreement "1" --> "*" AgreementParty
  RentalAgreement "1" --> "*" AgreementInvitation
  AgreementVersion "1" --> "*" ConsentRecord
  AgreementParty "1" --> "*" ConsentRecord
  RentalAgreement "1" --> "*" LegalVerificationRequest
  LegalVerificationRequest "1" --> "*" VerificationDecision
  RentalAgreement "1" --> "*" PoliceRegistrationRequest
  RentalAgreement "1" --> "*" GeneratedDocument
  GeneratedDocument "1" --> "*" DocumentVerificationToken
  RentalAgreement "1" --> "*" StoredDocument
  RentalAgreement "1" --> "*" RentalPaymentRecord
  RentalAgreement --> RentalAgreement : renewal_of
```

## 16. Sequence diagrams

### Consent bound to version hash

```mermaid
sequenceDiagram
  actor T as Tenant
  participant W as Web/API
  participant C as consents.services
  participant A as accounts.services (OTP)
  participant DB as PostgreSQL
  T->>W: open consent page
  W->>C: start_consent(user, agreement)
  C->>A: issue_otp(purpose=consent, context_hash=version.content_hash)
  A->>DB: store hashed OTP challenge
  A-->>T: SMS/console code (demo shows code)
  T->>W: code + typed signature + statement + version_id + content_hash
  W->>C: give_consent(...)
  C->>A: verify_otp (outside txn; attempts persist)
  C->>DB: BEGIN; lock agreement; re-check challenge.context_hash == current hash
  C->>DB: insert ConsentRecord; after_consent → maybe PARTIES_CONFIRMED; audit
  C->>DB: COMMIT
  W-->>T: confirmation
```

### Submission, legal review and police routing

```mermaid
sequenceDiagram
  actor L as Landlord
  participant S as agreements.services
  participant V as verification.legal
  actor LO as Legal officer
  participant R as registrations.services
  participant P as Police provider (mock)
  actor PO as Police officer
  participant G as documents.generation
  L->>S: submit_application
  S->>S: check identities, property, required docs, policy
  S->>V: open_legal_review (district reviewer)
  LO->>V: decision APPROVE
  V->>R: forward_to_police (station from area mapping)
  R->>P: submit(req)  [is_simulated=True]
  PO->>R: decide_registration APPROVE (+ reference)
  R->>S: READY_FOR_ACTIVATION
  S->>G: finalize_agreement_documents (PDF + QR + hash)
  S->>S: activate if start_date ≤ today
```

### Public verification

```mermaid
sequenceDiagram
  actor U as Anyone
  participant V as /verify/agreement/
  participant G as documents.generation
  U->>V: GET /verify/agreement/<token>/
  V->>G: lookup_token (HMAC of token)
  G-->>V: GeneratedDocument
  V-->>U: type, status, issue date, district, hash — no personal data
```

## 17. Activity diagram — agreement from draft to active

```mermaid
flowchart TD
  a([Start]) --> b[Landlord creates draft]
  b --> c[Invite tenant]
  c --> d{Tenant accepts invitation?}
  d -- no --> x([Invitation declined])
  d -- yes --> e[Send for review: lock version + hash]
  e --> f{Tenant accepts terms?}
  f -- correction --> g[Landlord edits → new version, consents invalidated] --> e
  f -- yes --> h[Each party consents with OTP]
  h --> i{All consented to same hash?}
  i -- no --> h
  i -- yes --> j[Submit: checks identity, property, documents]
  j --> k{Legal review required?}
  k -- yes --> l{Legal decision}
  l -- correction --> g
  l -- reject --> y([Rejected])
  l -- approve --> m
  k -- no --> m{Police registration required?}
  m -- yes --> n{Police decision}
  n -- correction --> g
  n -- reject --> y
  n -- approve --> o
  m -- no --> o[Generate final PDF + QR]
  o --> p{Start date reached?}
  p -- yes --> q([ACTIVE])
  p -- no --> r[Daily job activates on start date] --> q
```

## 18. State diagram — RentalAgreement.status

Generated from `ALLOWED_TRANSITIONS` in `apps/agreements/services.py`.

```mermaid
stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> INVITATION_SENT
  DRAFT --> AWAITING_TENANT_REVIEW
  INVITATION_SENT --> AWAITING_TENANT_REVIEW
  INVITATION_SENT --> CORRECTION_REQUESTED
  INVITATION_SENT --> DRAFT
  AWAITING_TENANT_REVIEW --> AWAITING_PARTY_CONSENT
  AWAITING_TENANT_REVIEW --> CORRECTION_REQUESTED
  AWAITING_TENANT_REVIEW --> DRAFT
  CORRECTION_REQUESTED --> DRAFT
  AWAITING_PARTY_CONSENT --> PARTIES_CONFIRMED
  AWAITING_PARTY_CONSENT --> CORRECTION_REQUESTED
  AWAITING_PARTY_CONSENT --> DRAFT
  PARTIES_CONFIRMED --> LEGAL_REVIEW_PENDING
  PARTIES_CONFIRMED --> REGISTRATION_PENDING
  PARTIES_CONFIRMED --> READY_FOR_ACTIVATION
  PARTIES_CONFIRMED --> DRAFT
  LEGAL_REVIEW_PENDING --> REGISTRATION_PENDING
  LEGAL_REVIEW_PENDING --> READY_FOR_ACTIVATION
  LEGAL_REVIEW_PENDING --> CORRECTION_REQUESTED
  REGISTRATION_PENDING --> READY_FOR_ACTIVATION
  REGISTRATION_PENDING --> CORRECTION_REQUESTED
  READY_FOR_ACTIVATION --> ACTIVE
  ACTIVE --> RENEWAL_REQUESTED
  ACTIVE --> TERMINATION_REQUESTED
  ACTIVE --> EXPIRED
  ACTIVE --> TERMINATED
  RENEWAL_REQUESTED --> ACTIVE
  RENEWAL_REQUESTED --> EXPIRED
  RENEWAL_REQUESTED --> TERMINATION_REQUESTED
  TERMINATION_REQUESTED --> ACTIVE
  TERMINATION_REQUESTED --> TERMINATED
  TERMINATION_REQUESTED --> EXPIRED
  EXPIRED --> [*]
  TERMINATED --> [*]
  CANCELLED --> [*]
  note right of CANCELLED: reachable from DRAFT, INVITATION_SENT, AWAITING_*, PARTIES_CONFIRMED, READY_FOR_ACTIVATION
```

### AgreementVersion.status

```mermaid
stateDiagram-v2
  [*] --> DRAFT
  DRAFT --> LOCKED: send_for_review (hash fixed)
  LOCKED --> SUPERSEDED: start_revision / correction
  SUPERSEDED --> [*]
```
