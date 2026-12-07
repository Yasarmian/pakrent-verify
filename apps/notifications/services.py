"""Notification service: in-app always, email/SMS per template and user preference. Idempotent via dedupe_key."""
import logging

from django.db import IntegrityError, transaction
from django.template import Context, Template
from django.utils import timezone

from integrations.email.sender import send_plain_email
from integrations.sms.providers import get_sms_provider

from .catalog import DEFAULTS
from .models import Notification, NotificationTemplate

logger = logging.getLogger("pakrent.notifications")


def _render(text, context):
    return Template(text).render(Context(context, autoescape=False))


def _template_for(code, language):
    tpl = NotificationTemplate.objects.filter(code=code, language=language, is_active=True).first()
    if tpl:
        return tpl.subject, tpl.body, tpl.send_email, tpl.send_sms
    default = DEFAULTS.get(code)
    if not default:
        return code.replace("_", " ").capitalize(), "", True, False
    subj_en, subj_ur, body_en, body_ur = default
    return (subj_ur, body_ur, True, False) if language == "ur" else (subj_en, body_en, True, False)


def notify(user, code, context=None, *, link="", level="info", dedupe_key="", email=True, sms=False):
    """Create an in-app notification and deliver email/SMS after the surrounding transaction commits."""
    if user is None:
        return None
    context = context or {}
    subject_t, body_t, tpl_email, tpl_sms = _template_for(code, getattr(user, "preferred_language", "en"))
    title = _render(subject_t, context)[:150]
    body = _render(body_t, context)
    try:
        with transaction.atomic():
            note = Notification.objects.create(recipient=user, code=code, level=level, title=title, body=body,
                                               link=link[:255], dedupe_key=dedupe_key[:120])
    except IntegrityError:
        return None  # already notified for this event (idempotent)

    profile = getattr(user, "profile", None)
    want_email = email and tpl_email and (profile is None or profile.receive_email)
    want_sms = (sms or tpl_sms) and user.mobile_number and (profile is None or profile.receive_sms)

    def deliver():
        updates = {}
        if want_email and send_plain_email(user.email, f"PakRent Verify: {title}", body):
            updates["email_sent_at"] = timezone.now()
        if want_sms and get_sms_provider().send(user.mobile_number, f"PakRent Verify: {title}"):
            updates["sms_sent_at"] = timezone.now()
        if updates:
            Notification.objects.filter(pk=note.pk).update(**updates)

    transaction.on_commit(deliver)
    return note


def notify_many(users, code, context=None, *, dedupe_key="", **kwargs):
    seen = set()
    for u in users:
        if u is not None and u.pk not in seen:
            seen.add(u.pk)
            notify(u, code, context, dedupe_key=dedupe_key, **kwargs)


def mark_read(user, notification_id):
    return Notification.objects.filter(recipient=user, pk=notification_id, is_read=False).update(
        is_read=True, read_at=timezone.now())
