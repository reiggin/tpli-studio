from django.utils import timezone

from .access import profile, sees_money
from .version import VERSION


def nav(request):
    user = request.user
    if not user.is_authenticated:
        return {"studio_version": VERSION}
    from .logic import leads_count, running_timer
    from .models import Task
    timer = running_timer(user)
    due = Task.objects.filter(owner=user, status=Task.Status.OPEN, due_date__lte=timezone.localdate()).count()
    return {
        "studio_version": VERSION,
        "me": profile(user),
        "can_money": sees_money(user),
        "nav_timer": timer,
        "nav_due": due,
        "nav_leads": leads_count(),
    }
