"""What the calendar shows: project dates, contact birthdays and US federal holidays."""
import calendar
from datetime import date, timedelta

from django.db.models import Q
from django.urls import reverse

from .models import Contact, Milestone, Project

KINDS = {
    "project": "Project date",
    "birthday": "Birthday",
    "holiday": "Federal holiday",
}


def nth_weekday(year, month, weekday, n):
    """The nth weekday of a month (weekday: Monday 0). n = -1 for the last one."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = date(year, month, calendar.monthrange(year, month)[1])
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def federal_holidays(year):
    """{date: name} for the 11 US federal holidays in a year, plus the weekday they are observed when they fall on a weekend."""
    days = {
        date(year, 1, 1): "New Year's Day",
        nth_weekday(year, 1, 0, 3): "Martin Luther King Jr. Day",
        nth_weekday(year, 2, 0, 3): "Washington's Birthday",
        nth_weekday(year, 5, 0, -1): "Memorial Day",
        date(year, 6, 19): "Juneteenth",
        date(year, 7, 4): "Independence Day",
        nth_weekday(year, 9, 0, 1): "Labor Day",
        nth_weekday(year, 10, 0, 2): "Columbus Day",
        date(year, 11, 11): "Veterans Day",
        nth_weekday(year, 11, 3, 4): "Thanksgiving Day",
        date(year, 12, 25): "Christmas Day",
    }
    out = dict(days)
    for d, name in days.items():
        if d.weekday() == 5:
            out[d - timedelta(days=1)] = f"{name} (observed)"
        elif d.weekday() == 6:
            out[d + timedelta(days=1)] = f"{name} (observed)"
    return out


def holidays_between(start, end):
    out = {}
    for y in range(start.year - 1, end.year + 2):  # a Saturday New Year's is observed the December before
        for d, name in federal_holidays(y).items():
            if start <= d <= end:
                out[d] = name
    return out


def birthday_in_year(bday, year):
    try:
        return bday.replace(year=year)
    except ValueError:  # Feb 29 in a common year
        return date(year, 3, 1)


def events_between(projects, start, end):
    """{date: [event, ...]} for every day in the range. projects: the projects this person can see."""
    out = {}

    def add(d, kind, label, url="", sub=""):
        out.setdefault(d, []).append({"kind": kind, "label": label, "url": url, "sub": sub})

    for d, name in holidays_between(start, end).items():
        add(d, "holiday", name)

    months = set()
    cur = date(start.year, start.month, 1)
    while cur <= end:
        months.add(cur.month)
        cur = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
    for c in Contact.objects.filter(birthday__isnull=False, birthday__month__in=months):
        for y in range(start.year, end.year + 1):
            d = birthday_in_year(c.birthday, y)
            if start <= d <= end:
                age = ""
                if c.birthday.year != Contact.NO_YEAR:
                    age = f"Turns {y - c.birthday.year}"
                add(d, "birthday", f"{c.name}'s birthday", reverse("contact_detail", args=[c.pk]),
                    " · ".join(x for x in [c.get_kind_display(), age] if x))

    live = projects.filter(status__in=[Project.Status.ACTIVE, Project.Status.ON_HOLD])
    for m in Milestone.objects.filter(project__in=live, date__gte=start, date__lte=end).select_related("project"):
        add(m.date, "project", m.name + (" (done)" if m.done else ""), reverse("project_detail", args=[m.project_id]),
            m.project.name)
    for p in live.filter(Q(start_date__range=(start, end)) | Q(target_date__range=(start, end))):
        if p.start_date and start <= p.start_date <= end:
            add(p.start_date, "project", "Project starts", reverse("project_detail", args=[p.pk]), p.name)
        if p.target_date and start <= p.target_date <= end:
            add(p.target_date, "project", "Target finish", reverse("project_detail", args=[p.pk]), p.name)
    order = {"holiday": 0, "project": 1, "birthday": 2}
    for evs in out.values():
        evs.sort(key=lambda e: order[e["kind"]])
    return out


def month_grid(year, month, projects, today):
    """Weeks (Sunday first) for a month, each day with its event kinds."""
    cal = calendar.Calendar(firstweekday=6)
    weeks = cal.monthdatescalendar(year, month)
    start, end = weeks[0][0], weeks[-1][-1]
    events = events_between(projects, start, end)
    grid = []
    for w in weeks:
        row = []
        for d in w:
            evs = events.get(d, [])
            kinds = []
            for e in evs:
                if e["kind"] not in kinds:
                    kinds.append(e["kind"])
            row.append({"date": d, "in_month": d.month == month, "today": d == today, "kinds": kinds,
                        "title": "; ".join(e["label"] + (f" ({e['sub']})" if e["sub"] else "") for e in evs)})
        grid.append(row)
    prev_m = date(year - (month == 1), 12 if month == 1 else month - 1, 1)
    next_m = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    return {"weeks": grid, "first": date(year, month, 1), "prev": prev_m, "next": next_m}
