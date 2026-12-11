"""Business rules: templates, stage moves, timers, rounding, budgets, project health and the Today screen."""
import math
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone

from .models import (FeeKind, FeeLine, FirmSettings, Installment, Lead, Milestone, Note, Priority, Profile,
                     Project, Stage, StageLog, Task, TemplateTask, TimeEntry, money)

# ---------------------------------------------------------------- time


def round_minutes(minutes, increment=None):
    """Round UP to the firm's increment. 0 stays 0."""
    if increment is None:
        increment = FirmSettings.get().rounding_minutes or 1
    minutes = int(minutes)
    if minutes <= 0:
        return 0
    if increment <= 1:
        return minutes
    return int(math.ceil(minutes / increment) * increment)


def default_fee_line(project):
    lines = list(project.fee_lines.select_related("service"))
    for line in lines:
        if line.is_hourly:
            return line
    return lines[0] if lines else None


def running_timer(user):
    return TimeEntry.objects.filter(user=user, running=True).select_related("project", "fee_line").first()


def snapshot(entry):
    """Copy the rate in force onto the entry. Called whenever the entry's line or person changes."""
    if entry.fee_line_id:
        entry.rate = entry.fee_line.rate_for(entry.user)
    else:
        entry.rate = 0
    return entry


@transaction.atomic
def start_timer(user, project, fee_line=None, task=None, note=""):
    stopped = None
    current = running_timer(user)
    if current:
        stopped = stop_timer(current)
    fee_line = fee_line or default_fee_line(project)
    entry = TimeEntry(user=user, project=project, fee_line=fee_line, task=task, stage=project.stage,
                      note=note, running=True, started_at=timezone.now(), date=timezone.localdate(),
                      billable=fee_line.default_billable() if fee_line else False)
    snapshot(entry).save()
    project.touch()
    return entry, stopped


@transaction.atomic
def stop_timer(entry, now=None):
    if not entry.running:
        return entry
    entry.minutes = round_minutes(entry.elapsed_minutes(now))
    entry.running = False
    entry.started_at = None
    entry.save()
    entry.project.touch()
    return entry


def line_usage(line):
    """Hours used on a fee line and how that compares with its estimate or cap."""
    minutes = line.time_entries.filter(running=False).aggregate(m=Sum("minutes"))["m"] or 0
    hours = Decimal(minutes) / Decimal(60)
    est = line.estimate_hours
    percent = int(hours / est * 100) if est else None
    billable = line.time_entries.filter(running=False, billable=True)
    unbilled = sum((e.amount for e in billable.exclude(status=TimeEntry.Status.BILLED)), Decimal("0.00"))
    billed = sum((e.amount for e in billable.filter(status=TimeEntry.Status.BILLED)), Decimal("0.00"))
    effective = None
    if line.kind in (FeeKind.FIXED, FeeKind.INSTALLMENT) and line.amount and hours:
        effective = money(line.amount / hours)
    s = FirmSettings.get()
    level = ""
    if percent is not None:
        if percent >= 100:
            level = "red"
        elif percent >= s.budget_alert_percent:
            level = "red" if line.is_capped else "amber"
        elif percent >= s.budget_warn_percent:
            level = "amber"
    return {"line": line, "minutes": minutes, "hours": hours, "estimate": est, "percent": percent,
            "bar": min(percent or 0, 100), "level": level, "unbilled": unbilled, "billed": billed,
            "effective_rate": effective}


def project_hours(project):
    minutes = project.time_entries.filter(running=False).aggregate(m=Sum("minutes"))["m"] or 0
    return Decimal(minutes) / Decimal(60)


def project_budget(project):
    """Hours used against hours estimated across the project's hourly lines."""
    used = Decimal(0)
    est = Decimal(0)
    for line in project.fee_lines.all():
        if line.is_hourly and line.estimate_hours:
            u = line_usage(line)
            used += u["hours"]
            est += line.estimate_hours
    if not est:
        return {"hours": project_hours(project), "estimate": None, "percent": None, "bar": 0}
    percent = int(used / est * 100)
    return {"hours": used, "estimate": est, "percent": percent, "bar": min(percent, 100)}

# ---------------------------------------------------------------- templates and stages


def admin_user():
    p = Profile.objects.filter(role=Profile.Role.ADMIN, user__is_active=True).select_related("user").first()
    return p.user if p else None


def stage_tasks_created(project, stage):
    return project.tasks.filter(stage=stage, from_template__isnull=False).exists()


def create_stage_tasks(project, stage, by=None, start=None):
    """Make the template's tasks for this stage, once per project and stage."""
    if not project.template_id or stage_tasks_created(project, stage):
        return []
    start = start or timezone.localdate()
    admin = admin_user()
    made = []
    for tt in TemplateTask.objects.filter(template_id=project.template_id, stage=stage):
        owner = project.lead_designer
        if tt.owner == TemplateTask.Owner.ADMIN and admin:
            owner = admin
        made.append(Task.objects.create(
            project=project, stage=stage, title=tt.title, owner=owner or by,
            due_date=start + timedelta(days=tt.offset_days), priority=tt.priority,
            repeat=tt.repeat, created_by=by, from_template=tt))
    return made


@transaction.atomic
def apply_template(project, by=None):
    t = project.template
    if not t:
        return
    project.revision_rounds_allowed = t.revision_rounds
    project.save(update_fields=["revision_rounds_allowed"])
    if not project.fee_lines.exists():
        for tl in t.fee_lines.select_related("service"):
            FeeLine.objects.create(project=project, kind=tl.kind, service=tl.service, label=tl.label,
                                   amount=tl.amount, estimate_hours=tl.estimate_hours, order=tl.order)
    StageLog.objects.get_or_create(project=project, stage=project.stage, left_at=None, defaults={"by": by})
    create_stage_tasks(project, project.stage, by=by)


def open_tasks_before(project, stage):
    """Open tasks in stages earlier than this one. Moving past them is allowed, with a warning."""
    return project.tasks.filter(status=Task.Status.OPEN, stage__lt=stage).order_by("stage", "due_date")


@transaction.atomic
def move_stage(project, new_stage, by=None):
    new_stage = int(new_stage)
    old = project.stage
    if new_stage == old:
        return []
    now = timezone.now()
    StageLog.objects.filter(project=project, left_at__isnull=True).update(left_at=now)
    StageLog.objects.create(project=project, stage=new_stage, entered_at=now, by=by)
    project.stage = new_stage
    if new_stage == Stage.REVIEW and old == Stage.DESIGN and project.revision_rounds_used < 99:
        project.revision_rounds_used += 1
    project.save(update_fields=["stage", "revision_rounds_used"])
    Note.objects.create(project=project, kind=Note.Kind.STAGE, author=by,
                        body=f"Moved from {Stage(old).label} to {Stage(new_stage).label}.")
    made = create_stage_tasks(project, new_stage, by=by)
    project.touch()
    return made


@transaction.atomic
def complete_task(task, by=None):
    if task.is_done:
        return None
    task.status = Task.Status.DONE
    task.completed_at = timezone.now()
    task.save(update_fields=["status", "completed_at"])
    nxt = None
    if task.repeat:
        nxt = Task.objects.create(project=task.project, stage=task.stage, title=task.title, notes=task.notes,
                                  owner=task.owner, due_date=task.next_due(), priority=task.priority,
                                  repeat=task.repeat, created_by=by)
    if task.project_id:
        task.project.touch()
    return nxt


def reopen_task(task):
    task.status = Task.Status.OPEN
    task.completed_at = None
    task.save(update_fields=["status", "completed_at"])

# ---------------------------------------------------------------- health and Today


def project_health(project, today=None):
    """Green, amber or red, with the reasons, for the portfolio board."""
    today = today or timezone.localdate()
    if not project.is_active:
        return "grey", [project.get_status_display()]
    s = FirmSettings.get()
    reasons_red, reasons_amber = [], []
    overdue = project.tasks.filter(status=Task.Status.OPEN, due_date__lt=today).count()
    if overdue:
        reasons_red.append(f"{overdue} overdue task{'s' if overdue != 1 else ''}")
    for line in project.fee_lines.all():
        if line.is_hourly and line.estimate_hours:
            u = line_usage(line)
            if u["level"] == "red":
                reasons_red.append(f"{line.label}: {u['percent']}% of hours used")
            elif u["level"] == "amber":
                reasons_amber.append(f"{line.label}: {u['percent']}% of hours used")
    if project.last_activity_at < timezone.now() - timedelta(days=s.stall_days):
        reasons_amber.append(f"No activity in {s.stall_days}+ days")
    soon = project.milestones.filter(done=False, date__gte=today, date__lte=today + timedelta(days=3)).first()
    if soon and project.tasks.filter(status=Task.Status.OPEN, due_date__lte=soon.date).exists():
        reasons_amber.append(f"{soon.name} on {soon.date:%m/%d} with open tasks")
    if project.revision_rounds_used > project.revision_rounds_allowed:
        reasons_amber.append("Past the revision rounds in the agreement")
    if reasons_red:
        return "red", reasons_red + reasons_amber
    if reasons_amber:
        return "amber", reasons_amber
    return "green", []


def next_task(project):
    return (project.tasks.filter(status=Task.Status.OPEN, waiting_on="")
            .order_by(F("due_date").asc(nulls_last=True), "priority", "id").first())


def ready_to_advance(project):
    """Every task in the current stage is done, so the project can move on."""
    if not project.is_active or project.stage >= Stage.FINALIZATION:
        return False
    stage_tasks = project.tasks.filter(stage=project.stage)
    return stage_tasks.exists() and not stage_tasks.filter(status=Task.Status.OPEN).exists()


def today_for(user, projects):
    """Everything the Today screen shows, in the order it shows it."""
    today = timezone.localdate()
    s = FirmSettings.get()
    mine = Task.objects.filter(owner=user, status=Task.Status.OPEN).select_related("project")
    active = projects.filter(status=Project.Status.ACTIVE)
    overdue = list(mine.filter(due_date__lt=today, waiting_on="").order_by("priority", "due_date"))
    due_today = list(mine.filter(due_date=today, waiting_on="").order_by("priority"))
    upcoming = list(mine.filter(due_date__gt=today, due_date__lte=today + timedelta(days=7), waiting_on="")
                    .order_by("due_date", "priority"))
    waiting = list(mine.exclude(waiting_on="").order_by("follow_up_date", "due_date"))
    for t in waiting:
        t.check_now = t.follow_up_date is None or t.follow_up_date <= today
    stall_cut = timezone.now() - timedelta(days=s.stall_days)
    stalled = list(active.filter(last_activity_at__lt=stall_cut).order_by("last_activity_at"))
    ready = [p for p in active.order_by("priority", "name") if ready_to_advance(p)]
    milestones = list(Milestone.objects.filter(project__in=active, done=False, date__gte=today,
                                               date__lte=today + timedelta(days=7))
                      .select_related("project").order_by("date"))
    leads = list(Lead.objects.filter(status__in=[Lead.Status.NEW, Lead.Status.PHONE_BOOKED, Lead.Status.PHONE_DONE])
                 .filter(Q(owner=user) | Q(owner__isnull=True))
                 .filter(Q(follow_up_date__lte=today) | Q(follow_up_date__isnull=True)).order_by("created_at"))
    timer = running_timer(user)
    alert = None
    if timer and timer.elapsed_minutes() >= float(s.timer_alert_hours) * 60:
        alert = f"This timer has run over {s.timer_alert_hours} hours. Stop it if you forgot."
    return {"today": today, "today_hour": timezone.localtime().hour, "waiting_now": sum(1 for t in waiting if t.check_now),
            "overdue": overdue, "due_today": due_today, "upcoming": upcoming,
            "waiting": waiting, "stalled": stalled, "ready": ready, "milestones": milestones,
            "leads": leads, "timer": timer, "timer_alert": alert, "stall_days": s.stall_days}

# ---------------------------------------------------------------- billing


def unbilled_groups(entries):
    """Group entries by client, project and fee line for the billing review."""
    groups = {}
    for e in entries:
        key = (e.project_id, e.fee_line_id)
        g = groups.setdefault(key, {"project": e.project, "line": e.fee_line, "entries": [],
                                    "minutes": 0, "amount": Decimal("0.00")})
        g["entries"].append(e)
        g["minutes"] += e.minutes
        g["amount"] += e.amount
    out = sorted(groups.values(), key=lambda g: ((g["project"].client.name if g["project"].client else g["project"].name).lower(),
                                                  g["project"].name.lower(), g["line"].label if g["line"] else ""))
    for g in out:
        g["hours"] = Decimal(g["minutes"]) / Decimal(60)
    return out


def leads_count():
    return Lead.objects.filter(status__in=[Lead.Status.NEW, Lead.Status.PHONE_BOOKED, Lead.Status.PHONE_DONE]).count()


def ensure_profiles():
    User = get_user_model()
    for u in User.objects.filter(profile__isnull=True):
        Profile.objects.create(user=u, role=Profile.Role.OWNER if u.is_superuser else Profile.Role.DESIGNER)


__all__ = ["Installment", "Priority"]
