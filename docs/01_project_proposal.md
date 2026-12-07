# 1–4. Project proposal, problem statement, objectives and scope

## 1. Project proposal

**PakRent Verify** — *One Platform. Every Rental Agreement. Secure, Transparent and Verifiable.*

A web platform (with a documented REST API for future Flutter apps) through which landlords, tenants and property
dealers prepare a structured rental agreement, confirm the *same* version electronically, have it reviewed by a legal
officer, forward it to the police station that has jurisdiction over the property, and obtain a verifiable PDF whose
authenticity anyone can check by QR code without seeing private data. The pilot targets **Abbottabad, Khyber
Pakhtunkhwa**; districts, police stations, policies and templates are data, so other districts and provinces can be
added without code changes.

The build delivered here is a **demonstration system**: all identity and police integrations are clearly labelled
mocks, every document carries the text "DEMONSTRATION DOCUMENT — NOT AN OFFICIAL GOVERNMENT REGISTRATION
CERTIFICATE", and only synthetic data is used.

## 2. Problem statement

Tenancy information in KP must be given to the police (KP Act XIV of 2014, s.4) and the agreement must be written,
include references and be notarised (s.3). In practice:

* agreements are hand-written or typed on stamp paper, with no reliable way to know which version each party agreed to;
* landlords make repeated visits to notaries and police stations, and the 7-day deadline is easily missed;
* police stations receive paper copies that are hard to search and impossible to verify later;
* tenants have no copy they can prove is genuine, and forged or altered agreements are hard to detect;
* nobody can tell, from a photocopy, whether an agreement is current, terminated or superseded.

## 3. Objectives

1. Produce complete, consistent, bilingual (English/Urdu) rental agreements from structured terms.
2. Guarantee that every party consents to the identical content (version control + SHA-256 + OTP-bound consent).
3. Route each application to the correct legal reviewer and police station automatically.
4. Give every stakeholder a role-appropriate dashboard and an auditable history.
5. Let anyone verify a document's authenticity and current status by QR code or file hash, with no private data shown.
6. Be secure by design (OWASP ASVS-aligned controls, encryption, append-only audit, least privilege).
7. Expose every function through a versioned, documented API for future mobile applications.
8. Remain honest: never present simulated verification as official.

## 4. Scope

**In scope (delivered):** accounts and roles (8), contact verification, MFA for privileged users, JWT API auth,
identity document upload with manual / simulated review, properties with multiple units, 10-step agreement wizard,
versioning and consent, legal review, police routing and (simulated) decisions, PDF generation (EN/UR) with QR,
public verification and hash check, renewal, termination, payment records, notifications (in-app, e-mail, SMS
provider interface), expiry reminders, dashboards, administration panels, audit log, REST API, OpenAPI/Swagger,
Postman collection, Docker/Render/Railway deployment, CI, documentation, demo mode.

**Out of scope:** real NADRA or police integrations (disabled until authorised), payment collection, stamp duty
calculation, Sub-Registrar registration, digital certificates under the ETO, the Flutter apps themselves.
