from django.utils import timezone

from .access import profile, sees_money
from .version import VERSION


_LOGO = None
_LOGO_DARK = None


def brand_logo():
    """The TPLI logo file, if one is in the static folder (logo.svg preferred)."""
    global _LOGO
    if _LOGO is None:
        from django.contrib.staticfiles import finders
        _LOGO = next((p for p in ("studio/logo.svg", "studio/logo.png") if finders.find(p)), "")
    return _LOGO


def brand_logo_dark():
    """The all-white TPLI logo, used on the dark theme."""
    global _LOGO_DARK
    if _LOGO_DARK is None:
        from django.contrib.staticfiles import finders
        _LOGO_DARK = "studio/logo-white.svg" if finders.find("studio/logo-white.svg") else ""
    return _LOGO_DARK


def theme_for(request):
    """Signed-in people get the theme saved on their profile; everyone else the cookie (login page)."""
    user = request.user
    if user.is_authenticated:
        return profile(user).theme or "light"
    return "dark" if request.COOKIES.get("theme") == "dark" else "light"


def nav(request):
    user = request.user
    base = {"studio_version": VERSION, "brand_logo": brand_logo(), "brand_logo_dark": brand_logo_dark(),
            "theme": theme_for(request)}
    if not user.is_authenticated:
        return base
    from .logic import leads_count, running_timer
    from .models import Task
    timer = running_timer(user)
    today = timezone.localdate()
    mine = Task.objects.filter(owner=user, status=Task.Status.OPEN, waiting_on="")
    due = mine.filter(due_date__lte=today).count()
    overdue = mine.filter(due_date__lt=today).count()
    return {
        **base,
        "me": profile(user),
        "can_money": sees_money(user),
        "nav_timer": timer,
        "nav_due": due,
        "nav_overdue": overdue,
        "nav_leads": leads_count(),
    }
