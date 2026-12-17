from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def hm(minutes):
    """90 -> 1:30"""
    try:
        m = int(minutes or 0)
    except (TypeError, ValueError):
        return ""
    return f"{m // 60}:{m % 60:02d}"


@register.filter
def hrs(value):
    """Decimal hours with one place: 12.5"""
    try:
        return f"{Decimal(value or 0):.1f}"
    except Exception:
        return ""


@register.filter
def usd(value):
    try:
        return f"${Decimal(value or 0):,.2f}"
    except Exception:
        return ""


@register.filter
def person(user):
    if not user:
        return ""
    return user.get_full_name() or user.username


@register.filter
def first_name(user):
    if not user:
        return ""
    return user.first_name or user.username


# Simple line icons drawn for TPLI Studio (24x24, stroked with the text color).
ICONS = {
    "today": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6l1.4 1.4M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4L6 18M18 6l1.4-1.4"/>',
    "projects": '<rect x="3" y="3" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="2"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="2"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="2"/>',
    "tasks": '<circle cx="12" cy="12" r="9"/><path d="M8.3 12.4l2.5 2.5 5-5.4"/>',
    "time": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5.2l3.3 2"/>',
    "billing": '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6M9 16h3"/>',
    "leads": '<path d="M5.5 5h13L21 13v5.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5V13z"/><path d="M3 13h5l1.5 3h5l1.5-3h5"/>',
    "contacts": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18 14.3c2.1.7 3.5 2.8 3.5 5.7"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/>',
    "back": '<path d="M15 5l-7 7 7 7"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3.5 6.5 12 13l8.5-6.5"/>',
    "send": '<path d="M21 3 10.5 13.5M21 3l-6.5 18-4-7.5L3 9.5 21 3z"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
    "eye": '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "settings": '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    "admin": '<path d="M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.5-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5.2l3.3 2"/>',
    "upload": '<path d="M12 15V4M7.5 8.5L12 4l4.5 4.5"/><path d="M4 15v3.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V15"/>',
    "calendar": '<rect x="3" y="4.5" width="18" height="16.5" rx="2.5"/><path d="M3 9.5h18M8 2.5v4M16 2.5v4"/>',
    "chevron-left": '<path d="M15 6l-6 6 6 6"/>',
    "sparkle": '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/>',
    "arrow": '<path d="M9 6l6 6-6 6"/>',
    "logout": '<path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3"/><path d="M10 16l-4-4 4-4M6 12h10"/>',
    "moon": '<path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5a8.5 8.5 0 1 0 10.7 10.7z"/>',
}


@register.simple_tag
def icon(name, cls=""):
    from django.utils.html import format_html, mark_safe
    if name == "play":
        return mark_safe('<svg class="ico fill %s" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l12-7.5z"/></svg>' % cls)
    paths = ICONS.get(name, "")
    return format_html('<svg class="ico {}" viewBox="0 0 24 24" aria-hidden="true">{}</svg>', cls, mark_safe(paths))


@register.filter
def initials(user):
    if not user:
        return ""
    parts = [p for p in (user.get_full_name() or user.username).split() if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


@register.filter
def health_label(level):
    return {"green": "On track", "amber": "Needs a look", "red": "At risk", "grey": "Not active"}.get(level, "")


@register.inclusion_tag("studio/_minical.html", takes_context=True)
def minical(context):
    """The sidebar month for the person signed in. Opens on the month of the day being viewed, if any."""
    from django.utils import timezone
    from ..access import visible_projects
    from ..calendar_data import month_grid
    request = context["request"]
    today = timezone.localdate()
    first = context.get("month") or today.replace(day=1)
    return {"cal": month_grid(first.year, first.month, visible_projects(request.user), today), "today": today,
            "selected": context.get("day")}


@register.filter
def get_item(d, key):
    return d.get(key, "") if d else ""


@register.filter
def pairs(value):
    """'a|A,b|B' to [('a', 'A'), ('b', 'B')] for small button rows in templates."""
    return [tuple(p.split("|", 1)) for p in value.split(",")]
