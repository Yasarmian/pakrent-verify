"""Reference data (provinces, Abbottabad demonstration jurisdictions, KP policy, agreement templates) and
fictional demonstration accounts. All names, stations and locality mappings for Abbottabad are illustrative
demonstration data and must be verified with official sources before any real use."""
import secrets

from django.db import transaction

PROVINCES = [("KP", "Khyber Pakhtunkhwa", "خیبر پختونخوا"), ("PB", "Punjab", "پنجاب"), ("SD", "Sindh", "سندھ"),
             ("BL", "Balochistan", "بلوچستان"), ("ICT", "Islamabad Capital Territory", "اسلام آباد"),
             ("GB", "Gilgit-Baltistan", "گلگت بلتستان"), ("AJK", "Azad Jammu and Kashmir", "آزاد جموں و کشمیر")]
ABBOTTABAD_TEHSILS = [("Abbottabad", "ایبٹ آباد"), ("Havelian", "حویلیاں"), ("Lora", "لورہ"),
                      ("Lower Tanawal", "لوئر تناول")]
# (code, station name, tehsil, [localities])
ABBOTTABAD_STATIONS = [
    ("DEMO-ATD-01", "Police Station City Abbottabad", "Abbottabad", ["Kehal", "Fawara Chowk", "Main Bazaar"]),
    ("DEMO-ATD-02", "Police Station Cantonment Abbottabad", "Abbottabad", ["Supply", "PMA Road", "Kakul Road"]),
    ("DEMO-ATD-03", "Police Station Mirpur", "Abbottabad", ["Jinnahabad", "Mirpur", "Banda Ali Khan"]),
    ("DEMO-ATD-04", "Police Station Nawanshehr", "Abbottabad", ["Nawanshehr", "Dhamtour Road", "Mandian"]),
    ("DEMO-ATD-05", "Police Station Galiyat", "Abbottabad", ["Nathia Gali", "Ayubia", "Dunga Gali"]),
    ("DEMO-ATD-06", "Police Station Havelian", "Havelian", ["Havelian City", "Kokmang"]),
    ("DEMO-ATD-07", "Police Station Lora", "Lora", ["Lora Bazaar"]),
    ("DEMO-ATD-08", "Police Station Sherwan", "Lower Tanawal", ["Sherwan"]),
]

KP_LEGAL_BASIS = (
    "Khyber Pakhtunkhwa Restriction of Rented Buildings (Security) Act, 2014 (Act XIV of 2014): written rent "
    "agreement with information sufficient to verify the tenant (s.3(1)); due care in verifying credentials and at "
    "least two references with CNIC details and contact numbers (s.3(2)-(3)); attestation by a Notary Public "
    "(s.3(4)); information to the local police station within seven days in the prescribed form with attested "
    "copies and particulars of male occupants over fourteen (s.4(1)); tenant acknowledgment receipt issued by "
    "police (s.4(2)-(3)). Verify current text, amendments and rules before production use."
)

EN_CLAUSES = [
    {"title": "Premises and term",
     "text": "The Landlord lets and the Tenant(s) take on rent {{ p.unit }} of {{ p.title }}, {{ p.address }}, "
             "{{ p.area }}, {{ p.city }}, for {{ t.purpose|lower }} use for {{ t.duration_months }} months from "
             "{{ t.start_date }} to {{ t.end_date }}{% if t.possession_date %}, with possession on "
             "{{ t.possession_date }}{% endif %}."},
    {"title": "Rent",
     "text": "The monthly rent is {{ t.currency }} {{ t.monthly_rent }}, payable on or before day "
             "{{ t.payment_due_day }} of each month."},
    {"title": "Security deposit and advance",
     "text": "The Tenant pays a refundable security deposit of {{ t.currency }} {{ t.security_deposit }} and "
             "advance rent of {{ t.currency }} {{ t.advance_rent }}. The deposit is returned at the end of the "
             "tenancy after lawful deductions for unpaid rent, unpaid utilities or damage beyond normal wear and tear."},
    {"title": "Rent increase",
     "text": "{% if t.rent_increase_percent != '0.00' %}The rent increases by {{ t.rent_increase_percent }}% every "
             "{{ t.rent_increase_interval_months }} months, as mutually agreed by the parties.{% else %}No rent "
             "increase applies during this term.{% endif %}"},
    {"title": "Utilities",
     "text": "{{ t.utilities_responsibility|default:'Electricity, gas and water bills for the tenancy period are payable by the Tenant.' }}"},
    {"title": "Maintenance",
     "text": "{{ t.maintenance_responsibility|default:'Minor day-to-day repairs are the Tenant\\'s responsibility; structural repairs are the Landlord\\'s responsibility.' }}"},
    {"title": "Use of premises",
     "text": "{{ t.usage_restrictions|default:'The premises shall be used only for the agreed purpose and in accordance with the law.' }}"},
    {"title": "Subletting",
     "text": "{% if t.subletting_allowed == 'True' %}Subletting is permitted on these conditions: "
             "{{ t.subletting_conditions }}{% else %}The Tenant shall not sublet or part with possession of the "
             "premises without the Landlord's prior written consent.{% endif %}"},
    {"title": "Damage",
     "text": "{{ t.damage_responsibility|default:'The Tenant is responsible for damage caused by the Tenant, occupants or visitors, other than normal wear and tear.' }}"},
    {"title": "Notice and termination",
     "text": "Either party may end this agreement by giving {{ t.notice_period_days }} days' written notice. "
             "{{ t.termination_conditions }}"},
    {"title": "Security-law obligations",
     "text": "The parties note that the Khyber Pakhtunkhwa Restriction of Rented Buildings (Security) Act, 2014 "
             "requires notary attestation of the rent agreement and information to the local police station within "
             "seven days. Recording this agreement on PakRent Verify does not by itself satisfy those obligations "
             "unless the related steps are completed with the competent authorities."},
    {"title": "Additional conditions",
     "text": "{{ t.additional_conditions|default:'None.' }}"},
]
UR_CLAUSES = [
    {"title": "جائیداد اور مدت",
     "text": "مالک مکان {{ p.title }} کا {{ p.unit }}، {{ p.address }}، {{ p.city }} کرایہ دار کو {{ t.duration_months }} "
             "ماہ کے لیے {{ t.start_date }} سے {{ t.end_date }} تک کرایہ پر دیتا ہے۔"},
    {"title": "کرایہ", "text": "ماہانہ کرایہ {{ t.currency }} {{ t.monthly_rent }} ہے جو ہر ماہ کی {{ t.payment_due_day }} تاریخ تک ادا کیا جائے گا۔"},
    {"title": "زر ضمانت اور پیشگی",
     "text": "کرایہ دار {{ t.currency }} {{ t.security_deposit }} قابل واپسی زر ضمانت اور {{ t.currency }} {{ t.advance_rent }} "
             "پیشگی کرایہ ادا کرتا ہے۔ زر ضمانت مدت ختم ہونے پر جائز کٹوتیوں کے بعد واپس کیا جائے گا۔"},
    {"title": "کرایہ میں اضافہ",
     "text": "{% if t.rent_increase_percent != '0.00' %}باہمی رضامندی سے ہر {{ t.rent_increase_interval_months }} ماہ بعد کرایہ میں "
             "{{ t.rent_increase_percent }} فیصد اضافہ ہوگا۔{% else %}اس مدت میں کرایہ میں کوئی اضافہ نہیں ہوگا۔{% endif %}"},
    {"title": "یوٹیلیٹی بل", "text": "{{ t.utilities_responsibility|default:'بجلی، گیس اور پانی کے بل کرایہ دار ادا کرے گا۔' }}"},
    {"title": "مرمت", "text": "{{ t.maintenance_responsibility|default:'معمولی مرمت کرایہ دار اور بنیادی مرمت مالک مکان کی ذمہ داری ہے۔' }}"},
    {"title": "ذیلی کرایہ داری",
     "text": "{% if t.subletting_allowed == 'True' %}ان شرائط پر ذیلی کرایہ داری کی اجازت ہے: {{ t.subletting_conditions }}"
             "{% else %}مالک مکان کی تحریری اجازت کے بغیر ذیلی کرایہ داری کی اجازت نہیں۔{% endif %}"},
    {"title": "نوٹس اور اختتام", "text": "کوئی بھی فریق {{ t.notice_period_days }} دن کا تحریری نوٹس دے کر یہ معاہدہ ختم کر سکتا ہے۔ {{ t.termination_conditions }}"},
    {"title": "سیکیورٹی قانون",
     "text": "خیبر پختونخوا کرایہ کی عمارات (سیکیورٹی) ایکٹ 2014 کے تحت نوٹری سے تصدیق اور سات دن کے اندر متعلقہ تھانے کو اطلاع ضروری ہے۔ "
             "اس پلیٹ فارم پر اندراج از خود ان تقاضوں کو پورا نہیں کرتا۔"},
    {"title": "اضافی شرائط", "text": "{{ t.additional_conditions|default:'کوئی نہیں۔' }}"},
    {"title": "ترجمہ", "text": "یہ اردو متن سہولت کے لیے ہے؛ مالی رقوم، تاریخیں اور حوالہ نمبر ہی معاہدے کے بنیادی ڈیٹا کا حصہ ہیں جن کا ہیش محفوظ ہے۔"},
]


@transaction.atomic
def seed_reference_data():
    import importlib

    from django.apps import apps as django_apps

    from apps.agreements.models import AgreementTemplate

    # Roles normally come from a data migration; re-seed idempotently in case the table was flushed.
    importlib.import_module("apps.accounts.migrations.0003_seed_roles").seed(django_apps, None)
    from apps.jurisdictions.models import District, Jurisdiction, JurisdictionPolicy, PoliceStation, Province, Tehsil

    provinces = {}
    for code, name, name_ur in PROVINCES:
        provinces[code], _ = Province.objects.update_or_create(code=code, defaults={"name": name, "name_ur": name_ur})
    kp = provinces["KP"]
    district, _ = District.objects.update_or_create(code="KP-ATD", defaults={
        "province": kp, "name": "Abbottabad", "name_ur": "ایبٹ آباد", "is_demo_data": True})
    tehsils = {}
    for name, name_ur in ABBOTTABAD_TEHSILS:
        tehsils[name], _ = Tehsil.objects.update_or_create(district=district, name=name, defaults={"name_ur": name_ur})
    for code, sname, tname, localities in ABBOTTABAD_STATIONS:
        station, _ = PoliceStation.objects.update_or_create(code=code, defaults={
            "district": district, "tehsil": tehsils[tname], "name": sname, "is_demo_data": True,
            "office_address": f"{sname} (demonstration record)"})
        for loc in localities:
            Jurisdiction.objects.update_or_create(tehsil=tehsils[tname], area_name=loc,
                                                  defaults={"police_station": station})
    if not JurisdictionPolicy.objects.filter(province=kp, district__isnull=True, is_active=True).exists():
        JurisdictionPolicy.objects.create(
            province=kp, name="KP tenancy registration (Act XIV of 2014)", legal_review_required=True,
            notary_attestation_required=True, police_registration_required=True, registration_deadline_days=7,
            references_required=2, occupant_details_required=True,
            occupant_details_note="Particulars of male members over fourteen living with the tenant (s.4(1)(d)).",
            required_documents=[], legal_basis=KP_LEGAL_BASIS)
    for lang, clauses, name in (("en", EN_CLAUSES, "Standard residential agreement"),
                                ("ur", UR_CLAUSES, "معیاری رہائشی کرایہ نامہ")):
        for purpose in ("RESIDENTIAL", "COMMERCIAL"):
            AgreementTemplate.objects.update_or_create(
                code=f"standard-{purpose.lower()}", version=1, language=lang,
                defaults={"name": name if purpose == "RESIDENTIAL" else name.replace("residential", "commercial"),
                          "purpose": purpose, "clauses": clauses, "is_active": True})
    return district


DEMO_ACCOUNTS = [
    # key, name, email, mobile, roles, assignment
    ("landlord", "Demo Landlord Ahmed (fictional)", "landlord@demo.pakrent.invalid", "03000000001", ["LANDLORD"], None),
    ("tenant", "Demo Tenant Bilal (fictional)", "tenant@demo.pakrent.invalid", "03000000002", ["TENANT"], None),
    ("tenant2", "Demo Tenant Sana (fictional)", "tenant2@demo.pakrent.invalid", "03000000003", ["TENANT"], None),
    ("dealer", "Demo Property Dealer (fictional)", "dealer@demo.pakrent.invalid", "03000000004", ["PROPERTY_DEALER"], None),
    ("legal", "Demo Legal Reviewer (fictional)", "legal@demo.pakrent.invalid", "03000000005", ["LEGAL_OFFICER"], "LEGAL_OFFICER"),
    ("police", "Demo Police Officer (fictional)", "police@demo.pakrent.invalid", "03000000006", ["POLICE_OFFICER"], "POLICE_OFFICER"),
    ("district_admin", "Demo District Administrator (fictional)", "district@demo.pakrent.invalid", "03000000007",
     ["DISTRICT_ADMIN"], "DISTRICT_ADMIN"),
    ("provincial_admin", "Demo Provincial Administrator (fictional)", "province@demo.pakrent.invalid", "03000000008",
     ["PROVINCIAL_ADMIN"], "PROVINCIAL_ADMIN"),
    ("sysadmin", "Demo System Administrator (fictional)", "sysadmin@demo.pakrent.invalid", "03000000009",
     ["SYSTEM_ADMIN"], None),
]


@transaction.atomic
def seed_demo_accounts(reset_passwords=True):
    """Create fictional demo accounts with freshly generated random passwords. Returns {key: (email, password)}."""
    from django.utils import timezone

    from apps.accounts.models import Role, User, UserProfile, UserRole
    from apps.identities.models import IdentityRecord
    from apps.jurisdictions.models import District, OfficerAssignment, PoliceStation

    district = District.objects.get(code="KP-ATD")
    station = PoliceStation.objects.get(code="DEMO-ATD-03")
    creds = {}
    users = {}
    for i, (key, name, email, mobile, roles, assignment) in enumerate(DEMO_ACCOUNTS, start=1):
        user = User.objects.filter(email=email).first()
        password = secrets.token_urlsafe(12)
        if user is None:
            user = User.objects.create_user(email=email, password=password, full_name=name,
                                            mobile_number="+92" + mobile[1:], is_demo_account=True,
                                            email_verified_at=timezone.now(), mobile_verified_at=timezone.now(),
                                            terms_accepted_at=timezone.now())
        elif reset_passwords:
            user.set_password(password)
            user.save(update_fields=["password"])
        else:
            password = "(unchanged)"
        UserProfile.objects.get_or_create(user=user, defaults={"city": "Abbottabad", "district": district})
        for code in roles:
            UserRole.objects.update_or_create(user=user, role=Role.objects.get(code=code),
                                              defaults={"status": "APPROVED", "decided_at": timezone.now(),
                                                        "decision_note": "Demonstration account"})
        if set(roles) - {"LANDLORD", "TENANT", "PROPERTY_DEALER"}:
            User.objects.filter(pk=user.pk).update(mfa_required=True)
        if not hasattr(user, "identity"):
            cnic = f"00000-{i:07d}-{i % 10}"  # synthetic: real CNICs never start with 00000
            rec = IdentityRecord(user=user, document_type="CNIC", name_on_document=name, status="NOT_SUBMITTED")
            rec.set_identity_number(cnic)
            rec.save()
        users[key] = user
        creds[key] = (email, password)
    sysadmin = users["sysadmin"]
    for key, kind in (("legal", "LEGAL_OFFICER"), ("police", "POLICE_OFFICER"), ("district_admin", "DISTRICT_ADMIN"),
                      ("provincial_admin", "PROVINCIAL_ADMIN")):
        scope = {"POLICE_OFFICER": {"police_station": station}, "PROVINCIAL_ADMIN": {"province": district.province}}.get(
            kind, {"district": district})
        OfficerAssignment.objects.get_or_create(user=users[key], kind=kind, is_active=True,
                                                defaults={"assigned_by": sysadmin, **scope})
    return creds, users
