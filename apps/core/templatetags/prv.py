from django import template
from django.utils.html import format_html

register = template.Library()

OK = {"ACTIVE", "PARTIES_CONFIRMED", "MANUALLY_REVIEWED", "OFFICIALLY_CONFIRMED", "APPROVED", "CLEAN", "VALID",
      "ACCEPTED", "PAID", "MUTUAL", "COMPLETED", "READY_FOR_ACTIVATION"}
BAD = {"REJECTED", "REVOKED", "CANCELLED", "TERMINATED", "QUARANTINED", "OVERDUE", "DISPUTED", "EXPIRED", "DENIED",
       "FAILURE", "HIGH"}
WARN = {"CORRECTION_REQUESTED", "ADDITIONAL_INFORMATION_REQUIRED", "PENDING", "PARTIAL", "RENEWAL_REQUESTED",
        "TERMINATION_REQUESTED", "SUPERSEDED", "INVITED", "WARNING", "INVITATION_SENT", "AWAITING_TENANT_REVIEW",
        "AWAITING_PARTY_CONSENT"}
MUTED = {"NOT_SUBMITTED", "DRAFT"}


@register.simple_tag
def status_badge(value, label=None):
    value = str(value or "")
    label = label or value.replace("_", " ").title()
    if value == "SIMULATED_APPROVAL":
        return format_html('<span class="badge badge-status status-sim" title="Simulated - not official">'
                           '<i class="bi bi-cone-striped"></i> {}</span>', label)
    cls = ("status-ok" if value in OK else "status-bad" if value in BAD else "status-warn" if value in WARN
           else "status-muted" if value in MUTED else "status-info")
    return format_html('<span class="badge badge-status {}">{}</span>', cls, label)


@register.filter
def pct_class(value):
    try:
        v = max(0, min(100, int(round(float(value) / 10.0) * 10)))
    except (TypeError, ValueError):
        v = 0
    return f"w-pct-{v}"


@register.filter
def get_item(mapping, key):
    return (mapping or {}).get(key)
