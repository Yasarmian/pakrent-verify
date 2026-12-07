"""ReportLab PDF rendering for agreements and acknowledgments (English and Urdu).

Urdu: ReportLab does not shape Arabic-script text itself, so text is shaped with `arabic_reshaper`, wrapped in
logical order, and then each line is re-ordered for display with `python-bidi` before drawing in Noto Naskh
Arabic (SIL Open Font License, bundled in static/fonts). Nastaliq is not used because ReportLab cannot render its
complex contextual positioning reliably; Naskh is a widely accepted Urdu print style.
"""
import io
from pathlib import Path

import arabic_reshaper
import qrcode
from bidi.algorithm import get_display
from django.conf import settings
from django.template import Context, Template
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

NAVY = colors.HexColor("#14284b")
TEAL = colors.HexColor("#0f766e")
LIGHT = colors.HexColor("#eef2f7")
DEMO_TEXT = "DEMONSTRATION DOCUMENT — NOT AN OFFICIAL GOVERNMENT REGISTRATION CERTIFICATE"
FONT_DIR = Path(settings.BASE_DIR) / "static" / "fonts"
_fonts_ready = False


def _register_fonts():
    global _fonts_ready
    if not _fonts_ready:
        pdfmetrics.registerFont(TTFont("Naskh", str(FONT_DIR / "NotoNaskhArabic-Regular.ttf")))
        pdfmetrics.registerFont(TTFont("Naskh-Bold", str(FONT_DIR / "NotoNaskhArabic-Bold.ttf")))
        _fonts_ready = True


LABELS = {
    "en": {
        "agreement_title": "Rental Agreement", "renewal_title": "Rental Agreement (Renewal)",
        "reference": "Agreement reference", "version": "Version", "issued": "Issue date", "hash": "Content SHA-256",
        "parties": "Parties", "role": "Role", "name": "Name", "identity": "Identity (masked)", "id_status": "Identity status",
        "property": "Property", "terms": "Rental terms", "clauses": "Terms and conditions",
        "witnesses": "References, witnesses and occupants", "kind": "Type", "relationship": "Relationship", "age": "Age",
        "consent": "Electronic consent record", "consented_at": "Confirmed at", "receipt": "Receipt", "method": "Method",
        "legal": "Legal review", "registration": "Police registration", "status": "Status",
        "verify": "Verify this document", "unit": "Unit", "address": "Address", "station": "Police station",
        "monthly_rent": "Monthly rent", "security_deposit": "Security deposit", "advance_rent": "Advance rent",
        "start_date": "Start date", "end_date": "End date", "duration_months": "Duration (months)",
        "possession_date": "Possession date", "payment_due_day": "Rent due day of month",
        "rent_increase_percent": "Rent increase (%)", "rent_increase_interval_months": "Increase interval (months)",
        "notice_period_days": "Notice period (days)", "page": "Page", "of": "of",
        "consent_note": ("Electronic consent means each party viewed this exact version and confirmed it with a "
                         "one-time code. It is not a cryptographic digital signature, notarisation or official "
                         "registration, and does not replace any signature, stamp duty or attestation required by law."),
        "verify_note": ("Scan the QR code or open the address to check this document's status on PakRent Verify. "
                        "The QR code verifies the platform record; comparing the file's SHA-256 hash verifies that the "
                        "file was not modified. Neither by itself establishes legal validity or official identity verification."),
        "not_required": "Not required by the applicable policy", "pending": "Not yet decided",
    },
    "ur": {
        "agreement_title": "کرایہ نامہ", "renewal_title": "کرایہ نامہ (تجدید)",
        "reference": "کرایہ نامہ حوالہ نمبر", "version": "ورژن", "issued": "تاریخ اجرا", "hash": "SHA-256",
        "parties": "فریقین", "role": "حیثیت", "name": "نام", "identity": "شناخت (پوشیدہ)", "id_status": "شناخت کی حیثیت",
        "property": "جائیداد", "terms": "کرایہ کی شرائط", "clauses": "شرائط و ضوابط",
        "witnesses": "ضامن، گواہ اور رہائشی", "kind": "قسم", "relationship": "رشتہ", "age": "عمر",
        "consent": "الیکٹرانک رضامندی کا ریکارڈ", "consented_at": "تصدیق کا وقت", "receipt": "رسید", "method": "طریقہ",
        "legal": "قانونی جائزہ", "registration": "پولیس رجسٹریشن", "status": "حیثیت",
        "verify": "اس دستاویز کی تصدیق کریں", "unit": "یونٹ", "address": "پتہ", "station": "تھانہ",
        "monthly_rent": "ماہانہ کرایہ", "security_deposit": "زر ضمانت", "advance_rent": "پیشگی کرایہ",
        "start_date": "تاریخ آغاز", "end_date": "تاریخ اختتام", "duration_months": "مدت (مہینے)",
        "possession_date": "قبضہ کی تاریخ", "payment_due_day": "کرایہ کی ادائیگی کا دن",
        "rent_increase_percent": "کرایہ میں اضافہ (%)", "rent_increase_interval_months": "اضافے کا وقفہ (مہینے)",
        "notice_period_days": "نوٹس کی مدت (دن)", "page": "صفحہ", "of": "از",
        "consent_note": ("الیکٹرانک رضامندی کا مطلب ہے کہ ہر فریق نے یہی ورژن دیکھا اور ایک وقتی کوڈ سے اس کی تصدیق کی۔ "
                         "یہ ڈیجیٹل دستخط، نوٹری تصدیق یا سرکاری رجسٹریشن نہیں ہے اور قانوناً درکار دستخط، اسٹامپ یا تصدیق کا متبادل نہیں۔"),
        "verify_note": ("کیو آر کوڈ اسکین کر کے اس دستاویز کی حیثیت دیکھیں۔ کیو آر کوڈ پلیٹ فارم ریکارڈ کی تصدیق کرتا ہے؛ "
                        "SHA-256 ہیش کا موازنہ فائل میں تبدیلی کا پتہ دیتا ہے۔ کوئی بھی قانونی حیثیت ثابت نہیں کرتا۔"),
        "not_required": "قابل اطلاق پالیسی کے تحت درکار نہیں", "pending": "ابھی فیصلہ نہیں ہوا",
    },
}
ROLE_LABELS = {"en": {"LANDLORD": "Landlord", "TENANT": "Tenant", "CO_TENANT": "Joint tenant",
                      "REFERENCE": "Reference", "WITNESS": "Witness", "OCCUPANT": "Occupant"},
               "ur": {"LANDLORD": "مالک مکان", "TENANT": "کرایہ دار", "CO_TENANT": "مشترکہ کرایہ دار",
                      "REFERENCE": "ضامن", "WITNESS": "گواہ", "OCCUPANT": "رہائشی"}}


# ---------------------------------------------------------------- text helpers
def _shape_ur(text):
    return arabic_reshaper.reshape(text)


def urdu_lines(text, font, size, width):
    """Wrap Urdu in logical order, then reorder each line for display (keeps line order correct)."""
    out = []
    for para in str(text).split("\n"):
        words, line = para.split(), ""
        for word in words:
            trial = f"{line} {word}".strip()
            if pdfmetrics.stringWidth(_shape_ur(trial), font, size) <= width or not line:
                line = trial
            else:
                out.append(get_display(_shape_ur(line)))
                line = word
        out.append(get_display(_shape_ur(line)) if line else "")
    return out


class Builder:
    def __init__(self, language="en"):
        _register_fonts()
        self.lang = language if language in LABELS else "en"
        self.rtl = self.lang == "ur"
        self.L = LABELS[self.lang]
        base_font = "Naskh" if self.rtl else "Helvetica"
        bold_font = "Naskh-Bold" if self.rtl else "Helvetica-Bold"
        align = TA_RIGHT if self.rtl else TA_LEFT
        self.font, self.bold = base_font, bold_font
        self.s_body = ParagraphStyle("body", fontName=base_font, fontSize=9.5, leading=15 if self.rtl else 13,
                                     alignment=align)
        self.s_small = ParagraphStyle("small", parent=self.s_body, fontSize=8, leading=12 if self.rtl else 10,
                                      textColor=colors.HexColor("#4b5563"))
        self.s_h1 = ParagraphStyle("h1", fontName=bold_font, fontSize=17, leading=24, textColor=NAVY,
                                   alignment=TA_CENTER)
        self.s_h2 = ParagraphStyle("h2", fontName=bold_font, fontSize=11.5, leading=18, textColor=NAVY,
                                   spaceBefore=8, spaceAfter=4, alignment=align)
        self.s_cell = ParagraphStyle("cell", parent=self.s_body, fontSize=8.5, leading=13 if self.rtl else 11)
        self.s_cell_latin = ParagraphStyle("cell_latin", fontName="Helvetica", fontSize=8.5, leading=11,
                                           alignment=align)

    def is_urdu_text(self, text):
        return any("؀" <= ch <= "ۿ" for ch in str(text))

    def p(self, text, style=None, width=170 * mm):
        style = style or self.s_body
        text = "" if text is None else str(text)
        if self.is_urdu_text(text):
            st = ParagraphStyle("u", parent=style, fontName="Naskh-Bold" if "Bold" in style.fontName else "Naskh",
                                alignment=TA_RIGHT if style.alignment != TA_CENTER else TA_CENTER)
            lines = urdu_lines(text, st.fontName, st.fontSize, width - 4)
            return Paragraph("<br/>".join(escape(line) for line in lines), st)
        if self.rtl and style.fontName.startswith("Naskh"):
            style = ParagraphStyle("lat", parent=style, fontName="Helvetica-Bold" if "Bold" in style.fontName
                                   else "Helvetica")
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    def h2(self, key):
        return self.p(self.L.get(key, key), self.s_h2)

    def kv_table(self, rows, widths=(55 * mm, 115 * mm)):
        data = []
        for k, v in rows:
            kc, vc = self.p(k, self.s_cell, widths[0]), self.p(v, self.s_cell, widths[1])
            data.append([vc, kc] if self.rtl else [kc, vc])
        w = tuple(reversed(widths)) if self.rtl else widths
        t = Table(data, colWidths=w)
        label_col = 1 if self.rtl else 0
        t.setStyle(TableStyle([
            ("BACKGROUND", (label_col, 0), (label_col, -1), LIGHT),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        return t

    def grid(self, header, rows, widths):
        hdr = [self.p(h, ParagraphStyle("hh", parent=self.s_cell, fontName=self.bold, textColor=colors.white), w)
               for h, w in zip(header, widths)]
        body = [[self.p(c, self.s_cell, w) for c, w in zip(r, widths)] for r in rows]
        data = [hdr] + body
        if self.rtl:
            data = [list(reversed(r)) for r in data]
            widths = list(reversed(widths))
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ]))
        return t


def qr_flowable(url, size=32 * mm):
    img = qrcode.make(url, box_size=6, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Image(buf, width=size, height=size)


def _draw_logo(c, x, y):
    c.saveState()
    c.setFillColor(NAVY)
    c.roundRect(x, y, 9 * mm, 9 * mm, 1.8 * mm, stroke=0, fill=1)
    c.setStrokeColor(colors.HexColor("#5eead4"))
    c.setLineWidth(1.6)
    p = c.beginPath()
    p.moveTo(x + 2.3 * mm, y + 4.6 * mm)
    p.lineTo(x + 4.0 * mm, y + 2.8 * mm)
    p.lineTo(x + 6.9 * mm, y + 6.4 * mm)
    c.drawPath(p, stroke=1, fill=0)
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(x + 11 * mm, y + 3.2 * mm, "PakRent Verify")
    c.setFont("Helvetica", 6.5)
    c.setFillColor(TEAL)
    c.drawString(x + 11 * mm, y + 0.4 * mm, "Secure, Transparent and Verifiable")
    c.restoreState()


def make_canvas_class(reference, version_label, verify_url, demo, labels):
    class NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self._decorate(total)
                super().showPage()
            super().save()

        def _decorate(self, total):
            w, h = A4
            if demo:
                self.saveState()
                self.setFillColor(colors.Color(0.85, 0.1, 0.1, alpha=0.10))
                self.setFont("Helvetica-Bold", 15)
                self.translate(w / 2, h / 2)
                self.rotate(35)
                self.drawCentredString(0, 12, "DEMONSTRATION DOCUMENT")
                self.setFont("Helvetica-Bold", 10)
                self.drawCentredString(0, -6, "NOT AN OFFICIAL GOVERNMENT REGISTRATION CERTIFICATE")
                self.restoreState()
            _draw_logo(self, 18 * mm, h - 17 * mm)
            self.setFont("Helvetica", 8)
            self.setFillColor(colors.HexColor("#374151"))
            self.drawRightString(w - 18 * mm, h - 11 * mm, reference)
            self.drawRightString(w - 18 * mm, h - 15 * mm, version_label)
            self.setStrokeColor(TEAL)
            self.setLineWidth(0.8)
            self.line(18 * mm, h - 19.5 * mm, w - 18 * mm, h - 19.5 * mm)
            self.line(18 * mm, 15 * mm, w - 18 * mm, 15 * mm)
            self.setFont("Helvetica", 7.5)
            self.drawString(18 * mm, 10.5 * mm, verify_url[:95])
            self.drawRightString(w - 18 * mm, 10.5 * mm, f"Page {self._pageNumber} of {total}")
            if demo:
                self.setFillColor(colors.HexColor("#b91c1c"))
                self.setFont("Helvetica-Bold", 7)
                self.drawCentredString(w / 2, 6.5 * mm, DEMO_TEXT)

    return NumberedCanvas


def _doc(buf, title):
    return SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=25 * mm,
                             bottomMargin=20 * mm, title=title, author="PakRent Verify",
                             subject="PakRent Verify platform document", creator="PakRent Verify")


def _demo_banner(b):
    t = Table([[Paragraph(f"<b>{DEMO_TEXT}</b><br/>Government verification shown in this document is simulated "
                          "or not officially confirmed. Fictional demonstration data only.",
                          ParagraphStyle("d", fontName="Helvetica", fontSize=8, leading=10.5,
                                         textColor=colors.HexColor("#7f1d1d")))]], colWidths=[174 * mm])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#dc2626")),
                           ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fef2f2")),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return t


def _verify_block(b, url, file_note=True):
    qr = qr_flowable(url)
    text = [b.p(b.L["verify"], b.s_h2, 130 * mm), b.p(url, b.s_cell_latin, 130 * mm), Spacer(1, 3),
            b.p(b.L["verify_note"], b.s_small, 130 * mm)]
    row = [text, qr] if not b.rtl else [qr, text]
    t = Table([row], colWidths=[136 * mm, 38 * mm] if not b.rtl else [38 * mm, 136 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.6, TEAL)]))
    return KeepTogether([Spacer(1, 6), t])


def _fmt_money(value, currency="PKR"):
    try:
        return f"{currency} {float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value or "")


# ---------------------------------------------------------------- documents
def render_agreement_pdf(*, content, clauses, consents, legal, registration, issue_date, verify_url, demo,
                         language="en"):
    b = Builder(language)
    L = b.L
    buf = io.BytesIO()
    ref = content["agreement_reference"]
    version_label = f"Version {content['version_number']}"
    doc = _doc(buf, f"Rental Agreement {ref}")
    story = []
    if demo:
        story += [_demo_banner(b), Spacer(1, 6)]
    story.append(b.p(L["renewal_title"] if content.get("renewal_of") else L["agreement_title"], b.s_h1))
    story.append(Spacer(1, 6))
    story.append(b.kv_table([(L["reference"], ref), (L["version"], str(content["version_number"])),
                             (L["issued"], issue_date), (L["hash"], content["_hash"])]))
    story.append(b.h2("parties"))
    roles = ROLE_LABELS[b.lang]
    story.append(b.grid([L["role"], L["name"], L["identity"], L["id_status"]],
                        [[roles.get(p["role"], p["role"]), p["name"], p.get("masked_id") or "-",
                          p.get("id_status", "").replace("_", " ").title()] for p in content["parties"]],
                        [32 * mm, 62 * mm, 38 * mm, 42 * mm]))
    prop = content["property"]
    story.append(b.h2("property"))
    story.append(b.kv_table([(L["property"], f"{prop['title']} ({prop['reference']})"), (L["unit"], prop["unit"]),
                             (L["address"], f"{prop['address']}, {prop['area']}, {prop['city']}, "
                                            f"Tehsil {prop['tehsil']}, District {prop['district']}, {prop['province']}"),
                             (L["station"], prop.get("police_station") or "-")]))
    t = content["terms"]
    cur = t.get("currency") or "PKR"
    story.append(b.h2("terms"))
    story.append(b.kv_table([
        (L["monthly_rent"], _fmt_money(t["monthly_rent"], cur)),
        (L["security_deposit"], _fmt_money(t["security_deposit"], cur)),
        (L["advance_rent"], _fmt_money(t["advance_rent"], cur)),
        (L["start_date"], t["start_date"]), (L["end_date"], t["end_date"]),
        (L["duration_months"], str(t["duration_months"])), (L["possession_date"], t.get("possession_date") or "-"),
        (L["payment_due_day"], t["payment_due_day"]), (L["rent_increase_percent"], t["rent_increase_percent"]),
        (L["rent_increase_interval_months"], t["rent_increase_interval_months"]),
        (L["notice_period_days"], t["notice_period_days"]),
    ]))
    story.append(b.h2("clauses"))
    for i, clause in enumerate(clauses, 1):
        story.append(b.p(f"{i}. {clause['title']}", ParagraphStyle("ct", parent=b.s_body, fontName=b.bold)))
        story.append(b.p(clause["text"]))
        story.append(Spacer(1, 3))
    if content.get("witnesses"):
        story.append(b.h2("witnesses"))
        story.append(b.grid([L["kind"], L["name"], L["relationship"], L["identity"], L["age"]],
                            [[roles.get(w["kind"], w["kind"]), w["name"], w.get("relationship") or "-",
                              w.get("masked_id") or "-", str(w.get("age") or "-")] for w in content["witnesses"]],
                            [26 * mm, 56 * mm, 32 * mm, 38 * mm, 22 * mm]))
    story.append(b.h2("consent"))
    if consents:
        story.append(b.grid([L["name"], L["role"], L["consented_at"], L["receipt"], L["method"]],
                            [[c["name"], roles.get(c["role"], c["role"]), c["at"], c["receipt"], c["method"]]
                             for c in consents], [48 * mm, 26 * mm, 40 * mm, 28 * mm, 32 * mm]))
    story.append(Spacer(1, 3))
    story.append(b.p(L["consent_note"], b.s_small))
    story.append(b.h2("legal"))
    story.append(b.kv_table(legal or [(L["status"], L["not_required"])]))
    story.append(b.h2("registration"))
    story.append(b.kv_table(registration or [(L["status"], L["not_required"])]))
    story.append(_verify_block(b, verify_url))
    doc.build(story, canvasmaker=make_canvas_class(ref, version_label, verify_url, demo, L))
    return buf.getvalue()


def render_simple_pdf(*, title, reference, version_label, rows, notes, verify_url, demo, language="en"):
    """One-page acknowledgment records (registration / termination / renewal)."""
    b = Builder(language)
    buf = io.BytesIO()
    doc = _doc(buf, f"{title} {reference}")
    story = []
    if demo:
        story += [_demo_banner(b), Spacer(1, 6)]
    story += [b.p(title, b.s_h1), Spacer(1, 8), b.kv_table(rows), Spacer(1, 8)]
    for note in notes:
        story += [b.p(note, b.s_small), Spacer(1, 3)]
    story.append(_verify_block(b, verify_url))
    doc.build(story, canvasmaker=make_canvas_class(reference, version_label, verify_url, demo, b.L))
    return buf.getvalue()


def render_clauses(template, content):
    """Render template clauses with the locked content (Django template syntax, autoescape off for PDF)."""
    if template is None:
        return []
    ctx = Context({"c": content, "t": content["terms"], "p": content["property"]}, autoescape=False)
    return [{"title": cl.get("title", ""), "text": Template(cl.get("text", "")).render(ctx).strip()}
            for cl in template.clauses]
