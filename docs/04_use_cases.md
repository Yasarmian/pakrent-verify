# 9. Use case diagram and descriptions

```mermaid
flowchart LR
  L([Landlord]); T([Tenant]); D([Property dealer]); LO([Legal officer]); P([Police officer])
  DA([District admin]); PA([Provincial admin]); SA([System admin]); PUB([Public])
  subgraph PakRent Verify
    UC1((Register / verify contact)); UC2((Verify identity)); UC3((Manage property & units))
    UC4((Create agreement)); UC5((Invite tenant)); UC6((Review / request correction))
    UC7((Consent with OTP)); UC8((Legal review)); UC9((Police registration decision))
    UC10((Download PDF)); UC11((Verify document)); UC12((Renew)); UC13((Terminate))
    UC14((Record payment)); UC15((Manage stations & mappings)); UC16((Manage policies & templates))
    UC17((Manage users & roles)); UC18((Verify audit chain))
  end
  L --- UC1 & UC2 & UC3 & UC4 & UC5 & UC7 & UC10 & UC12 & UC13 & UC14
  T --- UC1 & UC2 & UC6 & UC7 & UC10 & UC12 & UC13 & UC14
  D --- UC3 & UC4 & UC5
  LO --- UC8
  P --- UC9
  DA --- UC15
  PA --- UC16 & UC15
  SA --- UC17 & UC18
  PUB --- UC11
```

## Descriptions (main use cases)

### UC4 Create agreement
* **Actors:** Landlord (or Property dealer acting for a landlord).
* **Pre:** Actor has a verified contact; property exists with an available unit.
* **Main flow:** choose unit → enter terms (rent, deposit, start/end, notice, increase, utilities, purpose, clauses) → add references/witnesses → review the rendered draft → save. System creates `RentalAgreement` (DRAFT) and `AgreementVersion` v1 (DRAFT).
* **Alternatives:** unit already occupied for overlapping dates → error; end date beyond one year → Registration Act warning shown.
* **Post:** draft exists; audit `agreement_created`.

### UC5 Invite tenant
* Landlord enters tenant name + e-mail. A random token is generated; only its hash is stored; link expires.
* Tenant opens link, signs in or registers, accepts → becomes `AgreementParty` (ACCEPTED).
* Decline → invitation REJECTED, landlord notified.

### UC6 Review / request correction
* After `send_for_review` the version is **locked** (hash fixed); status AWAITING_TENANT_REVIEW.
* Tenant accepts terms → AWAITING_PARTY_CONSENT, or requests correction with a note → CORRECTION_REQUESTED; landlord edits, which creates a new version and invalidates consents.

### UC7 Consent with OTP
* Pre: version locked; user is a signatory party (dealers are refused).
* User reads the consent statement showing the version hash → requests code (OTP bound to the hash) → enters code, typed signature, ticks statement.
* System re-checks the hash still matches the current version, records `Consent` (IP, user agent, time). When all signatories have consented → PARTIES_CONFIRMED. The landlord (or dealer) then presses **Submit**, which checks identities, property verification and required documents before routing.
* Exceptions: wrong code (attempt counted, locked after limit), version changed (consent refused).

### UC8 Legal review
* Pre: legal officer assigned to the property's district; MFA session.
* Officer reviews identity documents, property documents and agreement content; decides APPROVE / REJECT / CORRECTION with a mandatory reason for non-approval.
* Approve → REGISTRATION_PENDING (forwarded to routed police station).

### UC9 Police registration decision (simulated)
* Pre: police officer assigned to the routed station.
* Officer sees the application, can request a correction, approve (optionally entering a reference number they issued), or reject.
* Approve → READY_FOR_ACTIVATION → ACTIVE on start date; final PDF generated. The PDF says the police step is a **simulated/manual record** unless an official provider is configured.

### UC11 Verify document
* Anyone scans the QR (opens `/verify/agreement/<token>/`), pastes the code on `/verify/`, or uploads a PDF on `/verify/hash/`.
* System shows: document type, status (active / expired / terminated / superseded), version hash match, issue date, district — never names, CNICs or addresses.

### UC12 Renew / UC13 Terminate
* Renewal: one party proposes new end date and rent; the other accepts → a **new linked agreement** (draft) is created that must go through consent and review again; the old one ends on its end date.
* Termination: one party requests with reason and vacation date; the other agrees (MUTUAL) or disputes; completion → TERMINATED, unit freed, termination acknowledgement PDF.

### UC15–UC18 Administration
* District admin: police stations, area→station mappings, staff assignments (legal/police) for their district only.
* Provincial admin: jurisdiction policies (versioned), agreement templates (versioned), district admins.
* System admin: users, role requests, suspension, session revocation, settings, security events, audit-chain verification.
