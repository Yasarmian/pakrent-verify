from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .models import Notification
from .services import mark_read


@login_required
def notification_list(request):
    page = Paginator(Notification.objects.filter(recipient=request.user), 25).get_page(request.GET.get("page"))
    return render(request, "notifications/list.html", {"page": page})


@login_required
def dropdown(request):
    items = Notification.objects.filter(recipient=request.user)[:8]
    return render(request, "notifications/_dropdown.html", {"items": items})


@login_required
@require_POST
def read(request, pk):
    mark_read(request.user, pk)
    note = Notification.objects.filter(recipient=request.user, pk=pk).first()
    if note and note.link.startswith("/"):
        return redirect(note.link)
    return redirect("notifications:list")


@login_required
@require_POST
def read_all(request):
    Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
    return redirect("notifications:list")
