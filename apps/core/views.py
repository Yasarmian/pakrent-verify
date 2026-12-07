from django import forms
from django.contrib import messages
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils.translation import gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.audit import services as audit
from apps.core import ratelimit

from .models import ContactMessage


def home(request):
    from apps.agreements.models import RentalAgreement
    from apps.properties.models import Property

    # Truthful platform counts straight from the database (no invented statistics).
    stats = {"properties": Property.objects.count(),
             "active": RentalAgreement.objects.filter(status="ACTIVE").count()}
    return render(request, "core/home.html", {"stats": stats})


def page(template):
    def view(request):
        return render(request, f"core/{template}.html")
    view.__name__ = f"page_{template}"
    return view


class ContactForm(forms.ModelForm):
    website = forms.CharField(required=False, widget=forms.HiddenInput)  # honeypot

    class Meta:
        model = ContactMessage
        fields = ["name", "email", "subject", "message"]
        widgets = {"name": forms.TextInput(attrs={"class": "form-control"}),
                   "email": forms.EmailInput(attrs={"class": "form-control"}),
                   "subject": forms.TextInput(attrs={"class": "form-control"}),
                   "message": forms.Textarea(attrs={"class": "form-control", "rows": 5})}


def contact(request):
    form = ContactForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data.get("website"):
            return redirect("core:contact")
        if not ratelimit.hit("contact", ratelimit.client_ip(request), 5, 3600):
            messages.error(request, _("Too many messages. Please try again later."))
        else:
            form.save()
            messages.success(request, _("Thank you. Your message has been received."))
            return redirect("core:contact")
    return render(request, "core/contact.html", {"form": form})


@require_GET
@never_cache
def health(request):
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
        db_ok = True
    except Exception:
        db_ok = False
    return JsonResponse({"status": "ok" if db_ok else "degraded", "database": db_ok},
                        status=200 if db_ok else 503)


def error_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def error_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def error_500(request):
    return render(request, "errors/500.html", status=500)


def csrf_failure(request, reason=""):
    audit.record("security.csrf_failure", outcome="DENIED", request=request)
    return render(request, "errors/403.html", status=403)
