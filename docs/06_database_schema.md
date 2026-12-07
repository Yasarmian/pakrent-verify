# Database schema, ERD and data dictionary

_Generated from the Django models by `scripts/generate_schema_docs.py`. Do not edit by hand._

Database: PostgreSQL 16. Primary keys are UUIDs except append-only logs (big integers). Monetary values are `numeric(12,2)` in PKR. Identity numbers are stored encrypted (Fernet) plus a keyed HMAC for uniqueness.

## Entity relationship diagram

```mermaid
erDiagram
    SystemSetting }o--|| User : "updated_by"
    IdempotencyRecord }o--|| User : "user"
    UserRole }o--|| User : "user"
    UserRole }o--|| Role : "role"
    UserRole }o--|| User : "decided_by"
    UserProfile |o--|| User : "user"
    UserProfile }o--|| District : "district"
    ProfessionalProfile }o--|| User : "user"
    ProfessionalProfile }o--|| District : "district"
    ProfessionalProfile }o--|| User : "reviewed_by"
    OTPChallenge }o--|| User : "user"
    UserSessionRecord }o--|| User : "user"
    AuditLog }o--|| User : "actor"
    SecurityEvent }o--|| User : "user"
    District }o--|| Province : "province"
    Tehsil }o--|| District : "district"
    PoliceStation }o--|| District : "district"
    PoliceStation }o--|| Tehsil : "tehsil"
    Jurisdiction }o--|| Tehsil : "tehsil"
    Jurisdiction }o--|| PoliceStation : "police_station"
    OfficerAssignment }o--|| User : "user"
    OfficerAssignment }o--|| PoliceStation : "police_station"
    OfficerAssignment }o--|| District : "district"
    OfficerAssignment }o--|| Province : "province"
    OfficerAssignment }o--|| User : "assigned_by"
    JurisdictionPolicy }o--|| Province : "province"
    JurisdictionPolicy }o--|| District : "district"
    JurisdictionPolicy }o--|| User : "updated_by"
    IdentityRecord |o--|| User : "user"
    IdentityRecord }o--|| User : "reviewer"
    IdentityVerificationRequest }o--|| IdentityRecord : "identity"
    IdentityVerificationRequest }o--|| User : "submitted_by"
    IdentityVerificationRequest }o--|| User : "assigned_reviewer"
    Property }o--|| User : "landlord"
    Property }o--|| Province : "province"
    Property }o--|| District : "district"
    Property }o--|| Tehsil : "tehsil"
    Property }o--|| PoliceStation : "police_station"
    PropertyOwner }o--|| Property : "property"
    PropertyOwner }o--|| User : "user"
    PropertyUnit }o--|| Property : "property"
    PropertyVerificationRequest }o--|| Property : "property"
    PropertyVerificationRequest }o--|| User : "submitted_by"
    PropertyVerificationRequest }o--|| User : "assigned_reviewer"
    StoredDocument }o--|| User : "uploaded_by"
    StoredDocument }o--|| StoredDocument : "supersedes"
    StoredDocument }o--|| IdentityRecord : "identity"
    StoredDocument }o--|| Property : "property"
    StoredDocument }o--|| RentalAgreement : "agreement"
    StoredDocument }o--|| LegalVerificationRequest : "legal_request"
    StoredDocument }o--|| TerminationRequest : "termination_request"
    StoredDocument }o--|| ProfessionalProfile : "professional_profile"
    GeneratedDocument }o--|| RentalAgreement : "agreement"
    GeneratedDocument }o--|| AgreementVersion : "version"
    GeneratedDocument }o--|| User : "generated_by"
    DocumentVerificationToken |o--|| GeneratedDocument : "document"
    AgreementTemplate }o--|| Province : "province"
    RentalAgreement }o--|| Property : "property"
    RentalAgreement }o--|| PropertyUnit : "unit"
    RentalAgreement }o--|| User : "landlord"
    RentalAgreement }o--|| User : "created_by"
    RentalAgreement }o--|| User : "prepared_by_dealer"
    RentalAgreement }o--|| AgreementTemplate : "template"
    RentalAgreement }o--|| AgreementVersion : "current_version"
    RentalAgreement }o--|| PoliceStation : "police_station"
    RentalAgreement }o--|| JurisdictionPolicy : "policy"
    RentalAgreement }o--|| RentalAgreement : "renewal_of"
    AgreementParty }o--|| RentalAgreement : "agreement"
    AgreementParty }o--|| User : "user"
    AgreementParty }o--|| AgreementVersion : "reviewed_version"
    AgreementVersion }o--|| RentalAgreement : "agreement"
    AgreementVersion |o--|| AgreementVersion : "previous_version"
    AgreementVersion }o--|| User : "created_by"
    AgreementTerms |o--|| AgreementVersion : "version"
    AgreementInvitation }o--|| RentalAgreement : "agreement"
    AgreementInvitation }o--|| AgreementParty : "party"
    AgreementInvitation }o--|| User : "invited_by"
    AgreementInvitation }o--|| User : "responded_by"
    Witness }o--|| RentalAgreement : "agreement"
    Witness }o--|| User : "added_by"
    RenewalRequest }o--|| RentalAgreement : "agreement"
    RenewalRequest }o--|| User : "requested_by"
    RenewalRequest }o--|| User : "responded_by"
    RenewalRequest |o--|| RentalAgreement : "renewal_agreement"
    TerminationRequest }o--|| RentalAgreement : "agreement"
    TerminationRequest }o--|| User : "requested_by"
    TerminationRequest }o--|| User : "acknowledged_by"
    TerminationRequest }o--|| User : "legal_decided_by"
    VersionViewRecord }o--|| User : "user"
    VersionViewRecord }o--|| AgreementVersion : "version"
    ConsentRecord }o--|| RentalAgreement : "agreement"
    ConsentRecord }o--|| AgreementVersion : "version"
    ConsentRecord }o--|| AgreementParty : "party"
    ConsentRecord }o--|| User : "user"
    LegalVerificationRequest }o--|| RentalAgreement : "agreement"
    LegalVerificationRequest }o--|| AgreementVersion : "version"
    LegalVerificationRequest }o--|| District : "district"
    LegalVerificationRequest }o--|| User : "assigned_officer"
    VerificationDecision }o--|| User : "decided_by"
    VerificationDecision }o--|| AgreementVersion : "agreement_version"
    VerificationDecision }o--|| IdentityVerificationRequest : "identity_request"
    VerificationDecision }o--|| PropertyVerificationRequest : "property_request"
    VerificationDecision }o--|| LegalVerificationRequest : "legal_request"
    VerificationDecision }o--|| PoliceRegistrationRequest : "police_request"
    PoliceRegistrationRequest }o--|| RentalAgreement : "agreement"
    PoliceRegistrationRequest }o--|| AgreementVersion : "version"
    PoliceRegistrationRequest }o--|| PoliceStation : "police_station"
    PoliceRegistrationRequest }o--|| User : "assigned_officer"
    RentalPaymentRecord }o--|| RentalAgreement : "agreement"
    RentalPaymentRecord }o--|| User : "recorded_by"
    Notification }o--|| User : "recipient"
```

## Data dictionary

### Core (`core`)

#### SystemSetting — table `core_systemsetting`

Key/value operational settings editable by system administrators (non-secret values only).

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `key` | varchar(80) | no | unique |
| `value` | jsonb | no |  |
| `description` | varchar(255) | no |  |
| `updated_by_id` | uuid | yes | FK → accounts_user |

#### ContactMessage — table `core_contactmessage`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `name` | varchar(120) | no |  |
| `email` | varchar(254) | no |  |
| `subject` | varchar(150) | no |  |
| `message` | text | no |  |
| `handled` | boolean | no |  |

#### IdempotencyRecord — table `core_idempotencyrecord`

Stores the first response of a critical API operation keyed by the client's Idempotency-Key.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `user_id` | uuid | no | FK → accounts_user |
| `key` | varchar(80) | no |  |
| `scope` | varchar(120) | no |  |
| `status_code` | smallint | no |  |
| `response_body` | jsonb | no |  |
| `created_at` | timestamp with time zone | no |  |

Constraints: `uniq_idempotency_key`

### Accounts and roles (`accounts`)

#### User — table `accounts_user`

Custom user: email login, UUID id, verified contact channels, lockout and suspension state.

| Column | Type | Null | Notes |
|---|---|---|---|
| `password` | varchar(128) | no |  |
| `last_login` | timestamp with time zone | yes |  |
| `is_superuser` | boolean | no | Designates that this user has all permissions without explicitly assigning them. |
| `id` | uuid | no | PK |
| `email` | varchar(254) | no | unique |
| `full_name` | varchar(150) | no |  |
| `mobile_number` | varchar(16) | no | E.164, e.g. +923001234567 |
| `email_verified_at` | timestamp with time zone | yes |  |
| `mobile_verified_at` | timestamp with time zone | yes |  |
| `is_active` | boolean | no |  |
| `is_staff` | boolean | no |  |
| `is_suspended` | boolean | no |  |
| `suspended_reason` | varchar(255) | no |  |
| `mfa_required` | boolean | no | Forced on for privileged roles |
| `failed_login_count` | smallint | no |  |
| `locked_until` | timestamp with time zone | yes |  |
| `is_demo_account` | boolean | no | Fictional demonstration account |
| `preferred_language` | varchar(5) | no | one of: en, ur |
| `terms_accepted_at` | timestamp with time zone | yes |  |
| `date_joined` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |

Indexes: `accounts_us_mobile__bd5794_idx`

#### Role — table `accounts_role`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `code` | varchar(32) | no | unique; one of: LANDLORD, TENANT, PROPERTY_DEALER, LEGAL_OFFICER, POLICE_OFFICER, DISTRICT_ADMIN, PROVINCIAL_ADMIN, SYSTEM_ADMIN |
| `name` | varchar(80) | no |  |
| `description` | varchar(255) | no |  |
| `is_privileged` | boolean | no |  |
| `requires_approval` | boolean | no |  |

#### UserRole — table `accounts_userrole`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `user_id` | uuid | no | FK → accounts_user |
| `role_id` | bigint | no | FK → accounts_role |
| `status` | varchar(12) | no | one of: PENDING, APPROVED, REJECTED, REVOKED |
| `requested_at` | timestamp with time zone | no |  |
| `decided_by_id` | uuid | yes | FK → accounts_user |
| `decided_at` | timestamp with time zone | yes |  |
| `decision_note` | varchar(255) | no |  |

Constraints: `uniq_user_role`, `role_not_self_decided`

Indexes: `accounts_us_status_a3c6f2_idx`

#### UserProfile — table `accounts_userprofile`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `user_id` | uuid | no | unique; FK → accounts_user |
| `father_or_husband_name` | varchar(150) | no |  |
| `gender` | varchar(10) | no | one of: male, female, other |
| `address` | varchar(255) | no |  |
| `city` | varchar(80) | no |  |
| `district_id` | bigint | yes | FK → jurisdictions_district |
| `show_contact_to_counterparties` | boolean | no |  |
| `receive_sms` | boolean | no |  |
| `receive_email` | boolean | no |  |

#### ProfessionalProfile — table `accounts_professionalprofile`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `user_id` | uuid | no | FK → accounts_user |
| `kind` | varchar(20) | no | one of: PROPERTY_DEALER, LEGAL_OFFICER, POLICE_OFFICER |
| `organization` | varchar(150) | no |  |
| `license_or_service_number` | varchar(60) | no |  |
| `office_address` | varchar(255) | no |  |
| `district_id` | bigint | yes | FK → jurisdictions_district |
| `status` | varchar(10) | no | one of: PENDING, APPROVED, REJECTED |
| `reviewed_by_id` | uuid | yes | FK → accounts_user |
| `reviewed_at` | timestamp with time zone | yes |  |
| `review_note` | varchar(255) | no |  |

Constraints: `uniq_professional_kind`

#### OTPChallenge — table `accounts_otpchallenge`

One-time code. Only an HMAC of the code is stored; codes expire, are single use and attempt-limited.

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `user_id` | uuid | no | FK → accounts_user |
| `purpose` | varchar(16) | no | one of: MOBILE_VERIFY, EMAIL_VERIFY, LOGIN_MFA, CONSENT |
| `channel` | varchar(8) | no |  |
| `code_hash` | varchar(64) | no |  |
| `context_hash` | varchar(64) | no |  |
| `expires_at` | timestamp with time zone | no |  |
| `attempts` | smallint | no |  |
| `max_attempts` | smallint | no |  |
| `consumed_at` | timestamp with time zone | yes |  |
| `invalidated_at` | timestamp with time zone | yes |  |

Indexes: `accounts_ot_user_id_749497_idx`

#### UserSessionRecord — table `accounts_usersessionrecord`

Device/session management: lets users see and revoke their active web sessions.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `user_id` | uuid | no | FK → accounts_user |
| `session_key_hash` | varchar(64) | no | unique |
| `user_agent` | varchar(200) | no |  |
| `ip_prefix` | varchar(45) | no |  |
| `last_seen_at` | timestamp with time zone | no |  |
| `revoked_at` | timestamp with time zone | yes |  |
| `mfa_passed` | boolean | no |  |

### Audit and security (`audit`)

#### AuditLog — table `audit_auditlog`

Append-only, hash-chained audit trail.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `event_id` | uuid | no | unique |
| `actor_id` | uuid | yes | FK → accounts_user |
| `actor_label` | varchar(80) | no | Masked actor identifier at event time |
| `actor_role` | varchar(32) | no |  |
| `action` | varchar(80) | no |  |
| `target_type` | varchar(60) | no |  |
| `target_id` | varchar(64) | no |  |
| `target_ref` | varchar(80) | no |  |
| `outcome` | varchar(8) | no | one of: SUCCESS, FAILURE, DENIED |
| `correlation_id` | varchar(64) | no |  |
| `ip_prefix` | varchar(45) | no |  |
| `metadata` | jsonb | no |  |
| `created_at` | timestamp with time zone | no |  |
| `prev_hash` | varchar(64) | no |  |
| `entry_hash` | varchar(64) | no | unique |

Indexes: `audit_audit_target__2d648a_idx`, `audit_audit_actor_i_ec0f72_idx`

#### AuditCheckpoint — table `audit_auditcheckpoint`

HMAC-signed snapshot of the chain head. Export these (e.g. to separate object storage or email) so that

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `last_entry_id` | bigint | no |  |
| `last_entry_hash` | varchar(64) | no |  |
| `entry_count` | bigint | no |  |
| `signature` | varchar(64) | no |  |
| `created_at` | timestamp with time zone | no |  |

#### SecurityEvent — table `audit_securityevent`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `kind` | varchar(24) | no | one of: LOGIN_FAILED, ACCOUNT_LOCKED, MFA_FAILED, OTP_EXHAUSTED, RATE_LIMITED, ACCESS_DENIED, UPLOAD_REJECTED, PASSWORD_CHANGED … |
| `severity` | varchar(8) | no | one of: INFO, WARNING, HIGH |
| `user_id` | uuid | yes | FK → accounts_user |
| `ip_prefix` | varchar(45) | no |  |
| `details` | jsonb | no |  |
| `created_at` | timestamp with time zone | no |  |
| `resolved` | boolean | no |  |

### Jurisdictions (`jurisdictions`)

#### Province — table `jurisdictions_province`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `code` | varchar(8) | no | unique |
| `name` | varchar(80) | no | unique |
| `name_ur` | varchar(80) | no |  |
| `is_active` | boolean | no |  |

#### District — table `jurisdictions_district`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `province_id` | bigint | no | FK → jurisdictions_province |
| `code` | varchar(12) | no | unique |
| `name` | varchar(80) | no |  |
| `name_ur` | varchar(80) | no |  |
| `is_active` | boolean | no |  |
| `is_demo_data` | boolean | no |  |

Constraints: `uniq_district_name`

#### Tehsil — table `jurisdictions_tehsil`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `district_id` | bigint | no | FK → jurisdictions_district |
| `name` | varchar(80) | no |  |
| `name_ur` | varchar(80) | no |  |
| `is_active` | boolean | no |  |

Constraints: `uniq_tehsil_name`

#### PoliceStation — table `jurisdictions_policestation`

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `district_id` | bigint | no | FK → jurisdictions_district |
| `tehsil_id` | bigint | yes | FK → jurisdictions_tehsil |
| `code` | varchar(20) | no | unique |
| `name` | varchar(120) | no |  |
| `office_address` | varchar(255) | no |  |
| `is_active` | boolean | no |  |
| `is_demo_data` | boolean | no |  |

Constraints: `uniq_station_name`

#### Jurisdiction — table `jurisdictions_jurisdiction`

Maps a locality (area / mohalla / sector) within a tehsil to the police station that covers it.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `tehsil_id` | bigint | no | FK → jurisdictions_tehsil |
| `police_station_id` | bigint | no | FK → jurisdictions_policestation |
| `area_name` | varchar(120) | no |  |
| `postal_code` | varchar(10) | no |  |
| `is_active` | boolean | no |  |

Constraints: `uniq_jurisdiction_area`

Indexes: `jurisdictio_postal__f09f4a_idx`

#### OfficerAssignment — table `jurisdictions_officerassignment`

Scopes a professional/administrative user to a station, district or province.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `user_id` | uuid | no | FK → accounts_user |
| `kind` | varchar(20) | no | one of: POLICE_OFFICER, LEGAL_OFFICER, DISTRICT_ADMIN, PROVINCIAL_ADMIN |
| `police_station_id` | bigint | yes | FK → jurisdictions_policestation |
| `district_id` | bigint | yes | FK → jurisdictions_district |
| `province_id` | bigint | yes | FK → jurisdictions_province |
| `assigned_by_id` | uuid | yes | FK → accounts_user |
| `valid_from` | date | no |  |
| `valid_until` | date | yes |  |
| `is_active` | boolean | no |  |

Constraints: `assignment_not_self`, `assignment_scope_present`, `uniq_active_assignment`

#### JurisdictionPolicy — table `jurisdictions_jurisdictionpolicy`

Configurable registration workflow per province (optionally overridden per district).

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `province_id` | bigint | no | FK → jurisdictions_province |
| `district_id` | bigint | yes | FK → jurisdictions_district |
| `name` | varchar(120) | no |  |
| `version` | integer | no |  |
| `effective_from` | date | no |  |
| `is_active` | boolean | no |  |
| `legal_review_required` | boolean | no |  |
| `notary_attestation_required` | boolean | no |  |
| `police_registration_required` | boolean | no |  |
| `registration_deadline_days` | smallint | no |  |
| `references_required` | smallint | no |  |
| `occupant_details_required` | boolean | no |  |
| `occupant_details_note` | varchar(255) | no |  |
| `required_documents` | jsonb | no | List of document category codes required before submission |
| `legal_basis` | text | no |  |
| `updated_by_id` | uuid | yes | FK → accounts_user |

Constraints: `uniq_active_policy`, `policy_deadline_positive`

### Identity verification (`identities`)

#### IdentityRecord — table `identities_identityrecord`

A person's identity claim. The identity number is encrypted at rest; a keyed hash enables duplicate

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `user_id` | uuid | no | unique; FK → accounts_user |
| `document_type` | varchar(10) | no | one of: CNIC, SNIC, NICOP, POC, PASSPORT |
| `identity_number_enc` | text | no |  |
| `identity_number_hash` | varchar(64) | no |  |
| `identity_last_digits` | varchar(4) | no |  |
| `name_on_document` | varchar(150) | no |  |
| `date_of_birth` | date | yes | Only collected where required |
| `status` | varchar(40) | no | one of: NOT_SUBMITTED, PENDING, UNDER_REVIEW, ADDITIONAL_INFORMATION_REQUIRED, MANUALLY_REVIEWED, SIMULATED_APPROVAL, OFFICIALLY_CONFIRMED, REJECTED … |
| `provider` | varchar(20) | no |  |
| `provider_reference` | varchar(80) | no |  |
| `verified_at` | timestamp with time zone | yes |  |
| `reviewer_id` | uuid | yes | FK → accounts_user |
| `rejection_reason` | varchar(255) | no |  |

Constraints: `uniq_identity_number`

Indexes: `identities__status_7db7d9_idx`

#### IdentityVerificationRequest — table `identities_identityverificationrequest`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `identity_id` | uuid | no | FK → identities_identityrecord |
| `submitted_by_id` | uuid | no | FK → accounts_user |
| `method` | varchar(20) | no | one of: contact, manual, mock, nadra |
| `status` | varchar(40) | no | one of: NOT_SUBMITTED, PENDING, UNDER_REVIEW, ADDITIONAL_INFORMATION_REQUIRED, MANUALLY_REVIEWED, SIMULATED_APPROVAL, OFFICIALLY_CONFIRMED, REJECTED … |
| `assigned_reviewer_id` | uuid | yes | FK → accounts_user |
| `provider_reference` | varchar(80) | no |  |
| `is_simulated` | boolean | no |  |
| `decided_at` | timestamp with time zone | yes |  |

Constraints: `one_open_identity_request`

### Properties (`properties`)

#### Property — table `properties_property`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `reference` | varchar(20) | no | unique |
| `landlord_id` | uuid | no | FK → accounts_user |
| `title` | varchar(150) | no |  |
| `category` | varchar(24) | no | one of: HOUSE, APARTMENT, FLAT, PORTION, SHOP, OFFICE, COMMERCIAL_BUILDING, HOSTEL … |
| `ownership_type` | varchar(12) | no | one of: SOLE, JOINT, INHERITED, LEASEHOLD, ATTORNEY, MANAGER |
| `province_id` | bigint | no | FK → jurisdictions_province |
| `district_id` | bigint | no | FK → jurisdictions_district |
| `tehsil_id` | bigint | no | FK → jurisdictions_tehsil |
| `city` | varchar(80) | no |  |
| `area` | varchar(120) | no | Locality / mohalla / sector |
| `house_number` | varchar(40) | no |  |
| `street_number` | varchar(40) | no |  |
| `complete_address` | varchar(255) | no |  |
| `postal_code` | varchar(10) | no |  |
| `police_station_id` | bigint | yes | FK → jurisdictions_policestation |
| `police_station_manually_set` | boolean | no |  |
| `ownership_document_reference` | varchar(80) | no | Fard / registry / allotment reference, if any |
| `verification_status` | varchar(40) | no | one of: NOT_SUBMITTED, PENDING, UNDER_REVIEW, ADDITIONAL_INFORMATION_REQUIRED, MANUALLY_REVIEWED, SIMULATED_APPROVAL, OFFICIALLY_CONFIRMED, REJECTED … |
| `is_active` | boolean | no |  |

Indexes: `properties__landlor_015f48_idx`, `properties__distric_87b0e0_idx`

#### PropertyOwner — table `properties_propertyowner`

Recorded owners of a property (supports joint/inherited ownership). Not an official land record.

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `property_id` | uuid | no | FK → properties_property |
| `user_id` | uuid | yes | FK → accounts_user |
| `owner_name` | varchar(150) | no |  |
| `share_percent` | numeric(5, 2) | no |  |
| `is_primary` | boolean | no |  |

Constraints: `owner_share_range`, `one_primary_owner`

#### PropertyUnit — table `properties_propertyunit`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `property_id` | uuid | no | FK → properties_property |
| `label` | varchar(60) | no | e.g. Ground floor, Apartment 101, Shop 2 |
| `floor` | varchar(30) | no |  |
| `description` | varchar(255) | no |  |
| `bedrooms` | smallint | yes |  |
| `occupancy` | varchar(12) | no | one of: AVAILABLE, RESERVED, OCCUPIED, UNAVAILABLE |
| `allows_shared_tenancy` | boolean | no | e.g. hostel rooms let to several tenants |
| `is_active` | boolean | no |  |

Constraints: `uniq_unit_label`

#### PropertyVerificationRequest — table `properties_propertyverificationrequest`

Manual review of ownership evidence. A positive result is MANUALLY_REVIEWED, never an official

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `property_id` | uuid | no | FK → properties_property |
| `submitted_by_id` | uuid | no | FK → accounts_user |
| `status` | varchar(40) | no | one of: NOT_SUBMITTED, PENDING, UNDER_REVIEW, ADDITIONAL_INFORMATION_REQUIRED, MANUALLY_REVIEWED, SIMULATED_APPROVAL, OFFICIALLY_CONFIRMED, REJECTED … |
| `assigned_reviewer_id` | uuid | yes | FK → accounts_user |
| `decided_at` | timestamp with time zone | yes |  |

Constraints: `one_open_property_request`

### Documents (`documents`)

#### StoredDocument — table `documents_storeddocument`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `category` | varchar(24) | no | one of: CNIC_FRONT, CNIC_BACK, ALT_IDENTITY, OWNERSHIP, PROPERTY_PHOTO, AUTHORIZATION_LETTER, PREVIOUS_AGREEMENT, STAMP_PAPER … |
| `uploaded_by_id` | uuid | no | FK → accounts_user |
| `file` | varchar(255) | no |  |
| `display_name` | varchar(120) | no | Sanitised label shown to authorised users |
| `content_type` | varchar(60) | no |  |
| `size_bytes` | integer | no |  |
| `sha256` | varchar(64) | no |  |
| `scan_status` | varchar(12) | no | one of: PENDING, CLEAN, QUARANTINED |
| `scan_detail` | varchar(255) | no |  |
| `version` | smallint | no |  |
| `supersedes_id` | uuid | yes | FK → documents_storeddocument |
| `is_current` | boolean | no |  |
| `retention_until` | date | yes |  |
| `deleted_at` | timestamp with time zone | yes |  |
| `identity_id` | uuid | yes | FK → identities_identityrecord |
| `property_id` | uuid | yes | FK → properties_property |
| `agreement_id` | uuid | yes | FK → agreements_rentalagreement |
| `legal_request_id` | uuid | yes | FK → verification_legalverificationrequest |
| `termination_request_id` | uuid | yes | FK → agreements_terminationrequest |
| `professional_profile_id` | uuid | yes | FK → accounts_professionalprofile |

Constraints: `document_nonempty`

#### GeneratedDocument — table `documents_generateddocument`

A platform-generated, finalised PDF. Immutable: never regenerated or overwritten once created.

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `version_id` | uuid | no | FK → agreements_agreementversion |
| `doc_type` | varchar(20) | no | one of: AGREEMENT, REGISTRATION_ACK, TERMINATION_ACK, RENEWAL_ACK |
| `language` | varchar(5) | no |  |
| `file` | varchar(255) | no |  |
| `sha256` | varchar(64) | no | unique |
| `size_bytes` | integer | no |  |
| `generated_by_id` | uuid | yes | FK → accounts_user |
| `is_demonstration` | boolean | no |  |
| `status` | varchar(12) | no | one of: VALID, SUPERSEDED, REVOKED |
| `status_reason` | varchar(255) | no |  |
| `status_changed_at` | timestamp with time zone | yes |  |

Constraints: `one_canonical_document_per_version`

#### DocumentVerificationToken — table `documents_documentverificationtoken`

Unpredictable public token embedded in the QR code. Only its SHA-256 is used for lookup.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `document_id` | uuid | no | unique; FK → documents_generateddocument |
| `token_hash` | varchar(64) | no | unique |
| `token_hint` | varchar(8) | no | First characters for support lookups |
| `is_active` | boolean | no |  |
| `created_at` | timestamp with time zone | no |  |
| `revoked_at` | timestamp with time zone | yes |  |
| `check_count` | integer | no |  |
| `last_checked_at` | timestamp with time zone | yes |  |

### Rental agreements (`agreements`)

#### AgreementTemplate — table `agreements_agreementtemplate`

Clause text used to render previews and PDFs. Versioned; the template code+version is part of the

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `code` | varchar(60) | no |  |
| `version` | integer | no |  |
| `language` | varchar(5) | no | one of: en, ur |
| `name` | varchar(120) | no |  |
| `province_id` | bigint | yes | FK → jurisdictions_province |
| `purpose` | varchar(12) | no | one of: RESIDENTIAL, COMMERCIAL |
| `clauses` | jsonb | no | Ordered list of {title, text} clauses (Django template syntax) |
| `is_active` | boolean | no |  |

Constraints: `uniq_template_version`

#### RentalAgreement — table `agreements_rentalagreement`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `reference` | varchar(24) | no | unique |
| `property_id` | uuid | no | FK → properties_property |
| `unit_id` | uuid | no | FK → properties_propertyunit |
| `landlord_id` | uuid | no | FK → accounts_user |
| `created_by_id` | uuid | no | FK → accounts_user |
| `prepared_by_dealer_id` | uuid | yes | FK → accounts_user |
| `template_id` | bigint | yes | FK → agreements_agreementtemplate |
| `language` | varchar(5) | no | one of: en, ur |
| `status` | varchar(24) | no | one of: DRAFT, INVITATION_SENT, AWAITING_TENANT_REVIEW, CORRECTION_REQUESTED, AWAITING_PARTY_CONSENT, PARTIES_CONFIRMED, LEGAL_REVIEW_PENDING, REGISTRATION_PENDING … |
| `legal_status` | varchar(40) | no | one of: NOT_SUBMITTED, PENDING, UNDER_REVIEW, ADDITIONAL_INFORMATION_REQUIRED, MANUALLY_REVIEWED, SIMULATED_APPROVAL, OFFICIALLY_CONFIRMED, REJECTED … |
| `registration_status` | varchar(40) | no | one of: NOT_SUBMITTED, PENDING, UNDER_REVIEW, ADDITIONAL_INFORMATION_REQUIRED, MANUALLY_REVIEWED, SIMULATED_APPROVAL, OFFICIALLY_CONFIRMED, REJECTED … |
| `is_exclusive` | boolean | no | Exclusive possession of the unit |
| `current_version_id` | uuid | yes | FK → agreements_agreementversion |
| `police_station_id` | bigint | yes | FK → jurisdictions_policestation |
| `policy_id` | bigint | yes | FK → jurisdictions_jurisdictionpolicy |
| `renewal_of_id` | uuid | yes | FK → agreements_rentalagreement |
| `start_date` | date | yes |  |
| `end_date` | date | yes |  |
| `submitted_at` | timestamp with time zone | yes |  |
| `activated_at` | timestamp with time zone | yes |  |
| `closed_at` | timestamp with time zone | yes |  |
| `status_reason` | varchar(255) | no |  |

Constraints: `one_active_exclusive_tenancy_per_unit`, `agreement_dates_order`

Indexes: `agreements__landlor_ddb50d_idx`, `agreements__police__a26e64_idx`, `agreements__end_dat_9ecede_idx`

#### AgreementParty — table `agreements_agreementparty`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `user_id` | uuid | yes | FK → accounts_user |
| `role` | varchar(10) | no | one of: LANDLORD, TENANT, CO_TENANT |
| `display_name` | varchar(150) | no |  |
| `status` | varchar(10) | no | one of: INVITED, ACCEPTED, REJECTED, REMOVED |
| `is_signatory` | boolean | no |  |
| `joined_at` | timestamp with time zone | yes |  |
| `reviewed_version_id` | uuid | yes | FK → agreements_agreementversion; Version whose terms this party accepted |

Constraints: `uniq_party_user`

#### AgreementVersion — table `agreements_agreementversion`

Immutable snapshot of agreed content once locked. Edits after locking create a new version.

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `version_number` | integer | no |  |
| `previous_version_id` | uuid | yes | unique; FK → agreements_agreementversion |
| `created_by_id` | uuid | no | FK → accounts_user |
| `status` | varchar(12) | no | one of: DRAFT, LOCKED, SUPERSEDED |
| `content` | jsonb | no | Canonical snapshot (set when locked) |
| `content_hash` | varchar(64) | no |  |
| `change_summary` | varchar(255) | no |  |
| `locked_at` | timestamp with time zone | yes |  |
| `superseded_at` | timestamp with time zone | yes |  |

Constraints: `uniq_version_number`, `locked_version_has_hash`

#### AgreementTerms — table `agreements_agreementterms`

Structured rental terms of one version (all money as Decimal).

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `version_id` | uuid | no | unique; FK → agreements_agreementversion |
| `purpose` | varchar(12) | no | one of: RESIDENTIAL, COMMERCIAL |
| `currency` | varchar(3) | no |  |
| `monthly_rent` | numeric(12, 2) | no |  |
| `security_deposit` | numeric(12, 2) | no |  |
| `advance_rent` | numeric(12, 2) | no |  |
| `start_date` | date | no |  |
| `end_date` | date | no |  |
| `possession_date` | date | yes |  |
| `payment_due_day` | smallint | no |  |
| `rent_increase_percent` | numeric(5, 2) | no |  |
| `rent_increase_interval_months` | smallint | no |  |
| `notice_period_days` | smallint | no |  |
| `utilities_responsibility` | text | no |  |
| `maintenance_responsibility` | text | no |  |
| `usage_restrictions` | text | no |  |
| `subletting_allowed` | boolean | no |  |
| `subletting_conditions` | text | no |  |
| `damage_responsibility` | text | no |  |
| `termination_conditions` | text | no |  |
| `additional_conditions` | text | no |  |

Constraints: `terms_rent_positive`, `terms_money_nonnegative`, `terms_dates_order`, `terms_due_day_range`, `terms_increase_range`, `terms_interval_positive`

#### AgreementInvitation — table `agreements_agreementinvitation`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `party_id` | uuid | no | FK → agreements_agreementparty |
| `email` | varchar(254) | no |  |
| `token_hash` | varchar(64) | no | unique |
| `invited_by_id` | uuid | no | FK → accounts_user |
| `status` | varchar(10) | no | one of: PENDING, ACCEPTED, REJECTED, EXPIRED, REVOKED |
| `expires_at` | timestamp with time zone | no |  |
| `responded_at` | timestamp with time zone | yes |  |
| `responded_by_id` | uuid | yes | FK → accounts_user |
| `response_note` | varchar(255) | no |  |

Constraints: `one_pending_invitation_per_party`

#### Witness — table `agreements_witness`

References, witnesses and co-occupants (one table; they differ only by `kind`).

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `kind` | varchar(10) | no | one of: REFERENCE, WITNESS, OCCUPANT |
| `full_name` | varchar(150) | no |  |
| `relationship` | varchar(60) | no |  |
| `identity_number_encrypted` | text | no |  |
| `identity_last_digit` | varchar(1) | no |  |
| `mobile_encrypted` | text | no |  |
| `age` | smallint | yes |  |
| `notice_acknowledged` | boolean | no | Submitter confirms the person was told their data is shared |
| `added_by_id` | uuid | no | FK → accounts_user |

Constraints: `witness_notice_required`

#### RenewalRequest — table `agreements_renewalrequest`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `requested_by_id` | uuid | no | FK → accounts_user |
| `proposed_end_date` | date | no |  |
| `proposed_monthly_rent` | numeric(12, 2) | no |  |
| `notes` | text | no |  |
| `status` | varchar(10) | no | one of: PENDING, ACCEPTED, REJECTED, CANCELLED, COMPLETED |
| `responded_by_id` | uuid | yes | FK → accounts_user |
| `responded_at` | timestamp with time zone | yes |  |
| `renewal_agreement_id` | uuid | yes | unique; FK → agreements_rentalagreement |

Constraints: `one_open_renewal`, `renewal_rent_positive`

#### TerminationRequest — table `agreements_terminationrequest`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `requested_by_id` | uuid | no | FK → accounts_user |
| `reason` | text | no |  |
| `notice_date` | date | no |  |
| `intended_vacation_date` | date | no |  |
| `status` | varchar(10) | no | one of: PENDING, MUTUAL, DISPUTED, COMPLETED, CANCELLED |
| `acknowledged_by_id` | uuid | yes | FK → accounts_user |
| `acknowledged_at` | timestamp with time zone | yes |  |
| `response_note` | varchar(500) | no |  |
| `legal_decision_note` | text | no | Decision recorded by an authorised legal reviewer, if any |
| `legal_decided_by_id` | uuid | yes | FK → accounts_user |
| `completed_at` | timestamp with time zone | yes |  |

Constraints: `one_open_termination`, `termination_dates_order`

### Consent (`consents`)

#### VersionViewRecord — table `consents_versionviewrecord`

Evidence that a user opened the full text of a specific version before consenting.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `user_id` | uuid | no | FK → accounts_user |
| `version_id` | uuid | no | FK → agreements_agreementversion |
| `first_viewed_at` | timestamp with time zone | no |  |

Constraints: `uniq_version_view`

#### ConsentRecord — table `consents_consentrecord`

Electronic consent to one exact agreement version (bound to its SHA-256 content hash).

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `version_id` | uuid | no | FK → agreements_agreementversion |
| `party_id` | uuid | no | FK → agreements_agreementparty |
| `user_id` | uuid | no | FK → accounts_user |
| `content_hash` | varchar(64) | no |  |
| `consented_at` | timestamp with time zone | no |  |
| `method` | varchar(20) | no | one of: OTP_CONFIRMATION, PASSWORD_REAUTH |
| `verification_method` | varchar(60) | no | e.g. sms-otp, email-otp, password |
| `evidence` | jsonb | no | Statement hash, view time, challenge id - no secrets |
| `ip_prefix` | varchar(45) | no |  |
| `user_agent` | varchar(200) | no |  |
| `receipt_number` | varchar(32) | no | unique |
| `idempotency_key` | varchar(80) | no |  |
| `signature_kind` | varchar(8) | no | one of: NONE, TYPED, DRAWN |
| `typed_signature` | varchar(150) | no |  |
| `is_valid` | boolean | no |  |
| `invalidated_at` | timestamp with time zone | yes |  |
| `invalidated_reason` | varchar(255) | no |  |

Constraints: `one_valid_consent`, `uniq_consent_idempotency`

### Verification (`verification`)

#### LegalVerificationRequest — table `verification_legalverificationrequest`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `version_id` | uuid | no | FK → agreements_agreementversion |
| `district_id` | bigint | no | FK → jurisdictions_district |
| `assigned_officer_id` | uuid | yes | FK → accounts_user |
| `status` | varchar(40) | no | one of: NOT_SUBMITTED, PENDING, UNDER_REVIEW, ADDITIONAL_INFORMATION_REQUIRED, MANUALLY_REVIEWED, SIMULATED_APPROVAL, OFFICIALLY_CONFIRMED, REJECTED … |
| `provider` | varchar(20) | no |  |
| `legal_reference` | varchar(80) | no | Notary register / attestation reference recorded by the reviewer |
| `notary_attestation_recorded` | boolean | no |  |
| `submitted_at` | timestamp with time zone | no |  |
| `decided_at` | timestamp with time zone | yes |  |

Constraints: `one_open_legal_request_per_version`

#### VerificationDecision — table `verification_verificationdecision`

Every decision on any verification request, linked to the exact agreement version where relevant.

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `kind` | varchar(10) | no | one of: IDENTITY, PROPERTY, LEGAL, POLICE |
| `decision` | varchar(20) | no | one of: START_REVIEW, APPROVE, REJECT, REQUEST_CORRECTION |
| `resulting_status` | varchar(40) | no | one of: NOT_SUBMITTED, PENDING, UNDER_REVIEW, ADDITIONAL_INFORMATION_REQUIRED, MANUALLY_REVIEWED, SIMULATED_APPROVAL, OFFICIALLY_CONFIRMED, REJECTED … |
| `decided_by_id` | uuid | no | FK → accounts_user |
| `reason` | text | no |  |
| `reference_number` | varchar(80) | no |  |
| `is_simulated` | boolean | no |  |
| `agreement_version_id` | uuid | yes | FK → agreements_agreementversion |
| `identity_request_id` | uuid | yes | FK → identities_identityverificationrequest |
| `property_request_id` | uuid | yes | FK → properties_propertyverificationrequest |
| `legal_request_id` | uuid | yes | FK → verification_legalverificationrequest |
| `police_request_id` | uuid | yes | FK → registrations_policeregistrationrequest |

Constraints: `decision_reason_required`, `simulated_never_official`

### Police registration (`registrations`)

#### PoliceRegistrationRequest — table `registrations_policeregistrationrequest`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `version_id` | uuid | no | FK → agreements_agreementversion |
| `police_station_id` | bigint | no | FK → jurisdictions_policestation |
| `assigned_officer_id` | uuid | yes | FK → accounts_user |
| `status` | varchar(40) | no | one of: NOT_SUBMITTED, PENDING, UNDER_REVIEW, ADDITIONAL_INFORMATION_REQUIRED, MANUALLY_REVIEWED, SIMULATED_APPROVAL, OFFICIALLY_CONFIRMED, REJECTED … |
| `provider` | varchar(20) | no |  |
| `is_simulated` | boolean | no |  |
| `registration_reference` | varchar(80) | no | SIMULATED-... for demo; official number only when authorised |
| `submitted_at` | timestamp with time zone | no |  |
| `deadline_at` | timestamp with time zone | yes |  |
| `decided_at` | timestamp with time zone | yes |  |

Constraints: `one_open_registration_per_version`, `simulated_registration_never_official`

Indexes: `registratio_police__42941f_idx`

### Rental payments (`payments`)

#### RentalPaymentRecord — table `payments_rentalpaymentrecord`

Optional record-keeping only. No money is processed and no card data is stored.

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `agreement_id` | uuid | no | FK → agreements_rentalagreement |
| `period_start` | date | no | First day of the rent period |
| `due_date` | date | no |  |
| `amount_due` | numeric(12, 2) | no |  |
| `amount_received` | numeric(12, 2) | no |  |
| `payment_date` | date | yes |  |
| `method` | varchar(14) | no | one of: CASH, BANK_TRANSFER, CHEQUE, JAZZCASH, EASYPAISA, OTHER |
| `receipt_reference` | varchar(60) | no |  |
| `recorded_by_id` | uuid | yes | FK → accounts_user |
| `tenant_acknowledged_at` | timestamp with time zone | yes |  |
| `notes` | varchar(255) | no |  |

Constraints: `uniq_payment_period`, `payment_amounts_valid`, `payment_not_absurd`

### Notifications (`notifications`)

#### NotificationTemplate — table `notifications_notificationtemplate`

Editable message templates. Bodies use Django template syntax with *non-sensitive* variables only.

| Column | Type | Null | Notes |
|---|---|---|---|
| `id` | bigint | no | PK |
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `code` | varchar(60) | no |  |
| `language` | varchar(5) | no | one of: en, ur |
| `subject` | varchar(150) | no |  |
| `body` | text | no |  |
| `send_email` | boolean | no |  |
| `send_sms` | boolean | no |  |
| `is_active` | boolean | no |  |

Constraints: `uniq_template_lang`

#### Notification — table `notifications_notification`

| Column | Type | Null | Notes |
|---|---|---|---|
| `created_at` | timestamp with time zone | no |  |
| `updated_at` | timestamp with time zone | no |  |
| `id` | uuid | no | PK |
| `recipient_id` | uuid | no | FK → accounts_user |
| `code` | varchar(60) | no |  |
| `level` | varchar(10) | no | one of: info, action, success, warning, security |
| `title` | varchar(150) | no |  |
| `body` | text | no |  |
| `link` | varchar(255) | no |  |
| `dedupe_key` | varchar(120) | no | Idempotency key: the same event never notifies a user twice |
| `is_read` | boolean | no |  |
| `read_at` | timestamp with time zone | yes |  |
| `email_sent_at` | timestamp with time zone | yes |  |
| `sms_sent_at` | timestamp with time zone | yes |  |

Constraints: `uniq_notification_dedupe`

Indexes: `notificatio_recipie_684eac_idx`

## Database-level protections (migrations)

| Object | Purpose |
|---|---|
| `audit_auditlog` trigger | Rejects UPDATE and DELETE (append-only audit log) |
| `agreements_agreementversion` trigger | Rejects content/hash changes once a version is locked |
| `agreements_agreementterms` trigger | Rejects changes to terms of a locked version |
| `documents_generateddocument` trigger | Rejects changes to file, hash or version of a generated PDF |
| `one_active_exclusive_tenancy_per_unit` | Partial unique index: one occupying exclusive tenancy per unit |
| `simulated_registration_never_official` | A simulated registration can never be stored as official |
