# 20. Requirements traceability matrix

Each functional requirement (docs/03_srs.md) mapped to design, implementation and automated tests. Test names are
real functions in `tests/`; run `pytest -k <name>` to execute one.

| Req | Design | Implementation | Tests |
|---|---|---|---|
| FR-01 Registration & contact verification | UC1 | `accounts.services.register_user`, `send_email_verification`, `confirm_mobile` | `test_landlord_creates_account`, `test_tenant_creates_account`, `test_user_verifies_contact_information`, `test_email_token` |
| FR-02 Login, lockout, MFA | Security §21 | `check_credentials`, `needs_mfa`, `verify_otp`, `accounts.views.mfa_view` | `test_lockout_after_failures`, `test_privileged_login_requires_mfa`, `test_otp_*`, `test_api_login_and_mfa` |
| FR-03 Roles & approval | UC17 | `request_role`, `decide_role_request`, `grant_role`, `revoke_role`, `set_suspension` | `test_professional_role_waits_for_approval`, `test_professional_request_approved_with_mfa`, `test_grant_and_revoke`, `test_suspension_rules`, `test_nobody_can_grant_system_admin` |
| FR-04 Identity verification | UC2, ADR-004 | `identities.services`, `integrations/identity/providers.py`, `verification.services.decide_identity` | `test_cnic_encrypted_at_rest`, `test_nadra_provider_disabled`, `test_mock_provider_inactive_outside_demo`, `test_manual_review_path`, `test_duplicate_identity_number_refused` |
| FR-05 Properties & units | UC3 | `properties.services` | `test_landlord_registers_property`, `test_update_add_unit_and_reroute`, `test_address_locked_while_agreement_active`, `test_property_review_reject` |
| FR-06 Police station routing | DFD 3.5 | `jurisdictions.services.route_police_station`, `correct_police_station` | `test_update_add_unit_and_reroute`, `test_legal_and_police_processing` |
| FR-07 Agreement wizard | UC4 | `agreements.views` (10 steps), `create_agreement`, `update_terms`, `add_witness` | `test_create_invite_accept_confirm`, `test_invalid_terms_rejected`, `test_witness_management`, `test_dealer_prepares_for_landlord` |
| FR-08 Versioning & hashes | State diagram | `build_content`, `_lock_version`, `start_revision`, DB trigger 0002 | `test_landlord_cannot_modify_finalized_version`, `test_database_constraint` |
| FR-09 Invitations | UC5 | `invite_tenant`, `accept_invitation`, `reject_invitation` | `test_invitation_bound_to_invitee_email`, `test_reject_invitation_and_correction_rules` |
| FR-10 Hash-bound OTP consent | Sequence §16, ADR-010 | `consents.services.give_consent`, `_record_consent`, `invalidate_consents` | `test_modified_agreement_invalidates_consent`, `test_consent_with_stale_hash_rejected`, `test_web_consent_flow` |
| FR-11 Submission & routing | Activity §17 | `submit_application`, `open_legal_review`, `forward_to_police` | `test_submission_requires_two_references`, `test_submission_requires_legal_attestation`, `test_submit_requires_documents_and_contact` |
| FR-12 Officer decisions & scoping | UC8, UC9 | `verification.legal`, `registrations.services.decide_registration` | `test_legal_and_police_processing`, `test_legal_reject_returns_for_correction`, `test_other_station_cannot_view_or_decide`, `test_legal_officer_outside_district` |
| FR-13 PDF with QR & disclaimer | ADR-002 | `documents.generation`, `documents/pdf.py` | `test_pdf_generated_with_hash_and_demo_label`, `test_finalized_documents_immutable` |
| FR-14 Public verification | UC11 | `documents.views` verify, `public_status` | `test_qr_url_opens_verification_page`, `test_modified_pdf_fails_integrity_check`, `test_public_verification_hides_sensitive_data`, `test_public_status_labels_simulation` |
| FR-15 Renewal & termination | UC12–13, ADR-003 | `agreements.lifecycle` | `test_renewal_creates_new_linked_version`, `test_renewal_activation_expires_original`, `test_termination_preserves_history`, `test_disputed_termination_goes_to_legal`, `test_termination_withdrawn` |
| FR-16 Payments | — | `payments.services` | `test_schedule_with_annual_increase`, `test_record_and_acknowledge` |
| FR-17 Notifications & reminders | — | `notifications.services.notify`, `agreements.jobs` | `test_reminders_and_expiry`, `test_ready_agreement_activates_on_start_date` |
| FR-18 Audit log | ADR-008 | `audit.services`, trigger 0002 | `test_chain_verifies`, `test_update_and_delete_blocked`, `test_tampering_detected`, `test_checkpoint_signature`, `test_denied_event_survives_rollback` |
| FR-19 Dashboards | — | `dashboards.services`, `dashboards.views` | `test_home_counts_are_real`, `test_dashboard_statistics_scoped`, `test_dashboard_queries_bounded` |
| FR-20 English/Urdu | — | `locale/ur`, LocaleMiddleware, RTL CSS | `test_urdu_is_rtl` |
| FR-21 REST API | docs/08_api.md | `apps/api` | `test_flow_after_invitation`, `test_property_endpoints`, `test_profile_and_errors`, `test_api_*` |
| FR-22 Demo mode | — | `core.demo_data`, `run_demo_scenario` | `test_demo_mode_refuses_official_reference`, `test_manual_provider_refuses_demo_account` |

| NFR | Evidence |
|---|---|
| NFR-01/02 Security & privacy | docs/11_security.md; `test_authz.py`, `test_uploads.py`, `test_services.py` |
| NFR-03 Integrity | `test_audit.py`, `test_workflow.py` |
| NFR-05 Performance | docs/PERFORMANCE.md, `test_performance.py` (query counts) |
| NFR-08 Portability | Dockerfile, CI workflow |
| NFR-12 Testability | docs/12_testing.md |

Legal requirements are traced separately in [10_legal_traceability_matrix.md](10_legal_traceability_matrix.md).
