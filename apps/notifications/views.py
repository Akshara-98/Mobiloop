from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .models import Notification


@login_required
def notification_list_view(request):
    notes = Notification.objects.filter(user=request.user)
    return render(request, "notifications/list.html", {"notifications": notes})


@login_required
def mark_read_view(request, pk: int):
    if request.method == "POST":
        note = get_object_or_404(Notification, pk=pk, user=request.user)
        note.is_read = True
        note.save(update_fields=["is_read"])
    return redirect("notifications:list")


@login_required
def mark_all_read_view(request):
    if request.method == "POST":
        Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return redirect("notifications:list")
