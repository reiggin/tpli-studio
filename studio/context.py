from django.utils import timezone

from .access import profile, sees_money
from .version import VERSION


_LOGO = None


def brand_logo():
    """The TPLI logo file, if one is in the static folder (logo.svg preferred)."""
    global _LOGO
    if _LOGO is None:
        from django.contrib.staticfiles import finders
        _LOGO = next((p for p in ("studio/logo.svg", "studio/logo.png") if finders.find(p)), "")
    return _LOGO


def nav(request):
    user = request.user
    if not user.is_authenticated:
        return {"studio_version": VERSION, "brand_logo": brand_logo()}
    from .logic import leads_count, running_timer
    from .models import Task
    timer = running_timer(user)
    today = timezone.localdate()
    mine = Task.objects.filter(owner=user, status=Task.Status.OPEN, waiting_on="")
    due = mine.filter(due_date__lte=today).count()
    overdue = mine.filter(due_date__lt=today).count()
    return {
        "studio_version": VERSION,
        "brand_logo": brand_logo(),
        "me": profile(user),
        "can_money": sees_money(user),
        "nav_timer": timer,
        "nav_due": due,
        "nav_overdue": overdue,
        "nav_leads": leads_count(),
    }
