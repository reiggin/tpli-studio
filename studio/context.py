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
    today = timezone.localdate()
    mine = Task.objects.filter(owner=user, status=Task.Status.OPEN, waiting_on="")
    due = mine.filter(due_date__lte=today).count()
    overdue = mine.filter(due_date__lt=today).count()
    return {
        "studio_version": VERSION,
        "me": profile(user),
        "can_money": sees_money(user),
        "nav_timer": timer,
        "nav_due": due,
        "nav_overdue": overdue,
        "nav_leads": leads_count(),
    }
