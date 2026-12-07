# 29. Administrator and officer manual

All officer and administrator accounts require **MFA**: after the password you enter a one-time code. Sessions
end after 30 minutes idle or 8 hours. Every action is recorded in the audit log.

## 1. Getting an officer role
1. Register as a normal user, verify e-mail and mobile.
2. **Profile → Request role** → *Legal officer* or *Police officer*; enter professional details (bar/licence number or service number, office) and upload proof.
3. A district administrator (or higher) approves. MFA is switched on automatically.
4. The administrator then **assigns** you to districts (legal) or a police station (police) under **Admin panel → Assignments**. Without an assignment your queue is empty.

## 2. Legal officer
**Review → Queue** lists items for your districts only:
* *Identity requests*: compare the uploaded CNIC images with the entered details. Approve, reject (reason required) or request correction.
* *Property requests*: check ownership evidence against the address.
* *Agreement applications*: read the locked version, the consents (with hashes and receipts) and attachments; confirm the KP Act checklist (written agreement, two references, notarisation evidence if required by policy). Approve → forwarded to the police station; Correction → returns to the landlord; Reject → closed with reason.
* *Disputed terminations*: decide whether the termination stands.

You cannot review anything in which you are a party.

## 3. Police officer
**Review → Registrations** lists applications routed to your station(s).
* Open an application to see the agreement, parties (CNIC always masked; the assigned officer can open the identity document images), property and references.
* **Request correction** (e.g. wrong station, missing reference) or **Approve** — optionally entering the reference number your station issued — or **Reject** with a reason.
* The queue shows each application's deadline (7 days from submission under the KP policy); reminders are sent before it passes.
* In demonstration mode decisions are labelled *simulated*; demo accounts cannot receive an official reference.

## 4. District administrator (Admin panel)
| Page | Use |
|---|---|
| Applications | All applications in your district, filter by status |
| Police stations | Add/edit stations (name, tehsil, address, contact) |
| Area mappings | Map tehsil + area (and optional postal code) → station; used for automatic routing |
| Assignments | Assign legal officers to districts and police officers to stations; end assignments |
| Users / Role requests | Approve or reject role requests within your scope; suspend users in your district |
| Audit trail | Events about agreements in your district |

When a property was routed to the wrong station, correct it from the property's admin view; the change is audited.

## 5. Provincial administrator
* **Policies**: per-province or per-district settings (legal review required, notary attestation required, police registration required, registration deadline days, references required, occupant details, required documents, legal basis). Saving creates a **new policy version**; agreements keep the version they were submitted under.
* **Templates**: agreement clause templates (English/Urdu) in JSON; saving creates a new version. Template text cannot contain template tags.
* **District admins**: appoint and remove district administrators.
* Province-wide statistics on the dashboard.

## 6. System administrator
* **Users**: search, view, grant/revoke roles, suspend (signs the user out everywhere), revoke sessions.
* **Settings**: runtime information (read-only: demo mode, providers, storage) and editable system settings.
* **Security**: failed logins, lockouts, access denials, OTP failures, admin access.
* **Audit**: browse and **Verify chain** (recomputes every hash; any break shows the first bad entry). A daily signed checkpoint is created by the scheduled job.
* **Break-glass Django admin** at `DJANGO_ADMIN_PATH` — only for superusers who also hold SYSTEM_ADMIN and completed MFA in this session. Use it only for repairs; prefer the admin panel.
* First account: `python manage.py create_system_admin --email ... --name ...` on the server.

## 7. Demo operations
```bash
python manage.py seed_reference_data        # provinces, Abbottabad demo stations/mappings, KP policy, templates
python manage.py seed_demo_accounts --output demo_credentials.txt   # 9 fictional accounts, random passwords
python manage.py run_demo_scenario          # PKR 30,000 / 60,000 deposit / 12 months / 30 days notice / 10% increase
python manage.py run_scheduled_jobs --date 2027-01-01   # simulate the daily job on a date
```
The Abbottabad stations and area mappings are **illustrative**; replace them with official data before real use.
