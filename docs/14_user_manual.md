# 28. User manual (landlords, tenants, property dealers)

> In demonstration deployments everything you see is fictional, and the police step is simulated. Documents
> carry the label "DEMONSTRATION DOCUMENT — NOT AN OFFICIAL GOVERNMENT REGISTRATION CERTIFICATE".

Switch language at any time with **English / اردو** in the top bar. The layout turns right-to-left in Urdu.

## 1. Create your account
1. **Register** → enter name, e-mail, mobile (03XXXXXXXXX), password (at least 10 characters, not a common word) and choose *Landlord*, *Tenant* or *Property dealer*.
2. Open the link sent to your e-mail. Then on **Profile → Verify mobile** enter the 6-digit SMS code (valid 5 minutes).
3. **Profile → Identity**: enter your CNIC number and upload clear photos of the front and back (JPEG/PNG/PDF, max 5 MB). A reviewer checks them; you are notified of the result. Your CNIC is stored encrypted and shown only as `*****-*******-3`.

Five wrong passwords lock the account for 15 minutes.

## 2. Landlord: add a property
1. **Properties → Add property**: title, category, full address, tehsil and area. The responsible police station is filled in automatically from the area.
2. Add units (e.g. *Ground floor*, *Flat 2*). Tick *shared tenancy* only if several separate tenancies may run at the same time in that unit.
3. Upload ownership evidence (fard, registry, allotment letter) and press **Submit for verification**.

## 3. Landlord: create an agreement (wizard)
1. **Agreements → New** → choose the unit.
2. Enter terms: monthly rent, deposit, advance, start and end dates, payment day, yearly increase, notice period, utilities, maintenance, use restrictions, subletting and extra conditions. *Terms longer than one year may need registration with the Sub-Registrar — the form warns you.*
3. Add the two references (required in KP) and any witnesses.
4. **Invite tenant**: enter their name and e-mail. They receive a link valid for a limited time.
5. When the tenant has joined, press **Send for review**. The text is now *locked*; its fingerprint (SHA-256 hash) is shown.

## 4. Tenant: review and confirm
1. Open the invitation link, sign in (or register with the same e-mail) and **Accept**.
2. Read the agreement. Either **Accept terms** or **Request correction** with a note. A correction sends it back to the landlord; any change produces a new version and you will review again.
3. **Confirm (consent)**: check the fingerprint matches what you read, type your full name, tick the statement and enter the SMS code. You receive a consent receipt number.

## 5. Landlord: submit
After all parties confirm, press **Submit**. The system checks identities, property verification and documents,
then sends the application to the legal reviewer and the police station for the property's area. You can follow
the status on the agreement page and the dashboard.

## 6. After approval
* **Download PDF** (English or Urdu). Every page has a QR code. Anyone who scans it sees whether the document is genuine and current — but no names, CNICs or addresses.
* The agreement becomes **Active** on its start date. A rent schedule is created.
* **Payments**: the tenant records each payment (amount, date, method, receipt); the landlord acknowledges it.
* Reminders arrive 30, 15, 7 and 0 days before the end date.

## 7. Renewal and termination
* **Renew**: propose a new end date and rent. When the other party accepts, a new linked agreement is drafted and goes through confirmation and review again. The old agreement stays on record.
* **Terminate**: give the reason and the vacation date. If the other party agrees, the agreement ends on that date; if they dispute it, a legal officer decides.

## 8. Property dealers
Dealers can create properties and prepare agreements **on behalf of a named landlord**, invite tenants and submit.
Dealers **cannot** confirm (consent) for either party — the landlord and tenant must confirm personally.

## 9. Verify a document (anyone)
Go to **Verify** on the home page: scan the QR code, enter the code printed under it, or upload the PDF to check
that it has not been changed.

## 10. Help
* Forgot password → **Login → Forgot password** (e-mail link).
* Notifications bell (top bar) lists everything waiting for you.
* Contact form on the home page reaches the administrators.
