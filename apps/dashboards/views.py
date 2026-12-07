from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from apps.audit.models import AuditLog, SecurityEvent
from apps.notifications.models import Notification

from . import services


@login_required
def home(request):
    roles = request.user.approved_role_codes()
    ctx = {"roles": roles, "notifications": Notification.objects.filter(recipient=request.user)[:6],
           "pending_roles": request.user.user_roles.filter(status="PENDING").select_related("role")}
    if "LANDLORD" in roles:
        ctx["landlord"] = services.landlord_summary(request.user)
    if "TENANT" in roles:
        ctx["tenant"] = services.tenant_summary(request.user)
    if "PROPERTY_DEALER" in roles:
        ctx["dealer"] = services.dealer_summary(request.user)
    if "LEGAL_OFFICER" in roles:
        ctx["legal"] = services.legal_summary(request.user)
    if "POLICE_OFFICER" in roles:
        ctx["police"] = services.police_summary(request.user)
    if roles & {"DISTRICT_ADMIN", "PROVINCIAL_ADMIN"}:
        ctx["district"] = services.admin_summary(request.user)
    if "SYSTEM_ADMIN" in roles:
        ctx["system"] = services.admin_summary(request.user, system=True)
        ctx["security_events"] = SecurityEvent.objects.all()[:6]
        ctx["recent_activity"] = AuditLog.objects.all()[:8]
    ctx["activity"] = AuditLog.objects.filter(actor=request.user)[:6]
    for key in ("landlord", "district", "system"):
        if key in ctx and "status_counts" in ctx[key]:
            sc = ctx[key]["status_counts"]
            ctx[key]["status_chart"] = {"labels": [k.replace("_", " ").title() for k in sc], "values": list(sc.values()),
                                        "label": "Agreements"}
    return render(request, "dashboards/home.html", ctx)
