# Legal requirements traceability matrix

> **Status of this document.** Prepared by the development team from primary legal texts for a *prototype*.
> It is **not legal advice** and has **not** been reviewed by a Pakistani lawyer, a provincial Home Department or
> the police. No claim of legal compliance is made. Every row marked *Uncertain* or *Outside platform* must be
> confirmed with a qualified advocate and the competent authority before any production use.

Research date: 2026-12-07. Pilot jurisdiction: Abbottabad, Khyber Pakhtunkhwa (KP).

## 1. Sources consulted

| # | Instrument | Source used | Notes |
|---|---|---|---|
| S1 | Khyber Pakhtunkhwa Restriction of Rented Buildings (Security) Act, 2014 (KP Act XIV of 2014) | Official text, KP Code (pakp.gov.pk) | Primary basis for the pilot workflow |
| S2 | Electronic Transactions Ordinance, 2002 (ETO) | State Bank of Pakistan copy of the Ordinance (sbp.org.pk ETC202.pdf) | Legal recognition of electronic documents/signatures and exclusions |
| S3 | Registration Act, 1908 (as applied in Pakistan) | Punjab Board of Revenue / FAOLEX copy | s.17(1)(d): compulsory registration of certain leases |
| S4 | Punjab Information of Temporary Residents Act, 2015 | Secondary summaries only (Khalid Zafar & Associates; Lahore Police "Tenants Registration" page) | **Official text not yet verified**; used only for future-expansion planning |
| S5 | Stamp Act, 1899 (provincial amendments) | Not verified in this phase | Stamp duty on leases varies by province; see row L-12 |

## 2. Distinctions the platform maintains

| Concept | What the platform does | What it is **not** |
|---|---|---|
| 1. Platform-generated rental agreement | Structured, versioned agreement text with SHA-256 content hash | Not a stamped, registered or notarised instrument |
| 2. Contact verification | E-mail link + SMS/e-mail OTP proving control of the contact channel | Not identity verification |
| 3. Manual document review | A legal reviewer inspects uploaded CNIC / ownership images and records a decision (`MANUALLY_REVIEWED`) | Not an official NADRA or revenue-record check |
| 4. Simulated identity verification | Mock provider returns `SIMULATED_APPROVAL` only for synthetic `00000-` CNICs in DEMO_MODE | Never presented as real verification |
| 5. Official identity verification | `AuthorizedNadraVerificationProvider` exists but is **disabled** (raises `ProviderNotAvailable`) | No NADRA endpoint, credential or response format is assumed |
| 6. Electronic consent | Explicit statement + OTP bound to the exact version hash; receipt number; evidence stored | Not notarisation; not a "secure electronic signature" within ETO s.2 |
| 7. Legally recognised electronic signature | Not implemented (would need a certification service provider under ETO) | — |
| 8. Legal attestation | Reviewer records the notary/attestation **reference** performed outside the platform | The platform does not notarise |
| 9. Official police registration | `ManualAuthorizedRegistrationProvider`: an authorised (non-demo) officer may record the official reference number of a registration done in the official system, only with DEMO_MODE off | No police API is integrated; demo approvals are `SIMULATED_APPROVAL` and a DB constraint prevents them ever becoming `OFFICIALLY_CONFIRMED` |

## 3. Matrix

| ID | Requirement (source) | Platform implementation | Evidence (code / test) | Status |
|---|---|---|---|---|
| L-01 | Rented premises to be let on a **written agreement** (S1 s.3(1)) | Structured agreement, PDF in English or Urdu | `apps/agreements/services.py::create_agreement`, `apps/documents/pdf.py`; `tests/test_workflow.py::TestDocuments` | Supported (as a written draft; see L-10/L-12) |
| L-02 | Agreement to contain particulars of landlord and tenant, CNIC details (S1 s.3) | Identity record per party (encrypted CNIC, masked in PDFs and screens) | `apps/identities`, `build_content` | Supported |
| L-03 | **Two references** with CNIC details (S1 s.3(3)) | Policy `references_required=2`; version cannot be locked without them | `send_for_review`; `tests/test_workflow.py::test_submission_requires_two_references` | Supported, configurable per policy |
| L-04 | Agreement to be **attested by a Notary Public** (S1 s.3(4)) | Policy `notary_attestation_required`; legal approval requires attestation reference + confirmation | `apps/verification/legal.py::decide_legal`; `test_submission_requires_legal_attestation` | Supported as a recorded *external* step; platform does not notarise |
| L-05 | Landlord to **inform the police within 7 days**, with attested copies (S1 s.4(1)) | Policy `registration_deadline_days=7`; deadline stored; reminders by daily job | `registrations/services.py::forward_to_police`, `agreements/jobs.py::registration_deadline_reminders` | Workflow supported; **official submission is outside the platform** |
| L-06 | Particulars of **male occupants over 14** (S1 s.4(1)) | Occupant records (name, relationship, age) with "occupant details" policy flag | `Witness(kind="OCCUPANT")`, `add_witness` | Supported (data capture) |
| L-07 | Police to give an **acknowledgment receipt** (S1 s.4(2)-(3)) | Registration acknowledgment PDF – *simulated* in DEMO_MODE, labelled as such | `generate_registration_ack`; `TestSimulatedNeverOfficial` | Demo only; official receipt must come from police |
| L-08 | Penalties for non-compliance (S1 s.10) | Informational only (help pages, legal basis text in policy) | `JurisdictionPolicy.legal_basis` | Informational |
| L-09 | Electronic documents and electronic signatures not denied legal effect (S2 s.3, s.7) | Electronic consent with integrity evidence (version hash, OTP, timestamp, IP prefix, receipt) | `apps/consents/services.py` | Supported for evidence; legal weight **Uncertain** (L-10) |
| L-10 | ETO **does not apply** to "a contract for sale or conveyance of immovable property or any interest in such property" (S2 s.31(1)(e)) | Consent screen and PDFs state that electronic consent does not replace signatures, stamp duty or attestation required by law; physical signing + notary attestation kept in the workflow | `CONSENT_STATEMENT`; PDF footer | **Uncertain** – whether a lease is an "interest in immovable property" for s.31 requires legal opinion |
| L-11 | Attestation/notarisation by electronic means requires prescribed procedures (S2 s.11) | Not implemented; notarisation stays physical | — | Outside platform |
| L-12 | **Stamp duty** on leases (S5) | Not computed or collected; PDF is not a stamp paper; "stamp/e-stamp evidence" document category can be uploaded | `DocumentCategory.STAMP_PAPER` | Outside platform – verify KP rates and e-stamping |
| L-13 | Leases **from year to year, for a term exceeding one year, or reserving a yearly rent** require registration with the Sub-Registrar (S3 s.17(1)(d)) | Agreement form shows a Registration Act s.17 warning on the end date; no Sub-Registrar integration | `default_terms` (12 months), help text | **Uncertain / Outside platform** for >12 months and renewals; legal review required |
| L-14 | Punjab: landlords/tenants/dealers to inform police (reported deadline 48 hours of possession) (S4) | Policy model supports per-province deadlines and requirements; Punjab not configured | `JurisdictionPolicy` | Not enabled – official text must be verified first |
| L-15 | Do not fabricate government verification | Mock providers labelled "SIMULATED"; NADRA and official police providers disabled; DB constraint | `integrations/*/providers.py`; `test_mock_provider_inactive_outside_demo` | Supported |
| L-16 | Privacy of personal data | Field encryption, masking, minimal public verification page, access logging | `docs/11_security_architecture.md` | Supported technically; no Pakistani data-protection statute in force was relied on |

## 4. What can be digitised vs. what needs institutions

| Step | Digitisable on this platform | Requires authorised institution |
|---|---|---|
| Drafting, versioning, review, consent evidence | Yes | — |
| Contact verification | Yes | — |
| Identity verification | Manual document review only | NADRA verification under a formal agreement |
| Notary attestation | Recording the reference only | Notary Public (KP Act s.3(4)) |
| Stamp duty | Uploading evidence only | Provincial stamp authority / e-stamp |
| Sub-Registrar registration (if > 1 year) | No | Sub-Registrar (Registration Act) |
| Police information | Preparing the application, routing, simulated decision | Police station / Khidmat centre (official receipt) |

## 5. Open questions for legal review

1. Does s.31(1)(e) ETO exclude residential tenancy agreements of ≤ 12 months from electronic execution?
2. Does KP accept an electronically prepared agreement that is printed, signed and notarised as satisfying s.3?
3. Can police information under KP Act s.4 be delivered electronically (e.g. through an existing provincial portal)?
4. Applicable KP stamp duty and whether e-stamping is available in Abbottabad.
5. Retention periods for tenancy records and identity images.
