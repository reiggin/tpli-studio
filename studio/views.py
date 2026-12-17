import json
from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import logic
from .access import can_see_project, profile, sees_everything, sees_money, visible_projects
from .forms import (ContactForm, ConvertLeadForm, FeeLineForm, InstallmentForm, IntakeForm, LeadForm, MilestoneForm,
                    NoteForm, PhaseForm, ProjectForm, QuickTaskForm, TaskForm, TimeEntryForm)
from .models import (PHASES, Contact, FeeLine, Installment, Lead, Milestone, Note, Phase, Project, Stage, Task,
                     TimeEntry)


def is_htmx(request):
    return request.headers.get("HX-Request") == "true"


def get_project(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if not can_see_project(request.user, project):
        raise Http404
    return project


def money_only(request):
    if not sees_money(request.user):
        raise PermissionDenied


def back(request, fallback):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and nxt.startswith("/") and not nxt.startswith("//"):
        return redirect(nxt)
    return redirect(fallback)

# ---------------------------------------------------------------- Today


@login_required
def today(request):
    ctx = logic.today_for(request.user, visible_projects(request.user))
    ctx["quick"] = QuickTaskForm()
    if sees_money(request.user):
        from .models import Service
        ctx["missing_rates"] = list(Service.objects.filter(active=True, billable=True, default_rate=0)
                                    .exclude(name="Consultation").values_list("name", flat=True))
    return render(request, "studio/today.html", ctx)

# ---------------------------------------------------------------- projects


def project_card(p, today):
    health, reasons = logic.project_health(p, today)
    return {"p": p, "health": health, "reasons": reasons, "next": logic.next_task(p),
            "budget": logic.project_budget(p)}


@login_required
def projects(request):
    view = request.GET.get("view", "board")
    status = request.GET.get("status", "active")
    who = request.GET.get("who", "")
    qs = visible_projects(request.user).select_related("client", "lead_designer")
    if status == "active":
        qs = qs.filter(status__in=[Project.Status.ACTIVE, Project.Status.ON_HOLD])
    elif status in Project.Status.values:
        qs = qs.filter(status=status)
    if who == "me":
        qs = qs.filter(Q(lead_designer=request.user) | Q(team=request.user)).distinct()
    today_ = timezone.localdate()
    cards = [project_card(p, today_) for p in qs]
    if request.GET.get("attention"):
        cards = [c for c in cards if c["health"] in ("red", "amber")]
    columns = []
    for name, stages in PHASES:
        col = [c for c in cards if c["p"].stage in stages]
        col.sort(key=lambda c: ({"red": 0, "amber": 1, "green": 2, "grey": 3}[c["health"]], c["p"].priority, c["p"].stage))
        columns.append({"name": name, "cards": col})
    order = request.GET.get("sort", "priority")
    keyf = {"priority": lambda c: (c["p"].priority, c["p"].name.lower()),
            "due": lambda c: (c["next"].due_date if c["next"] and c["next"].due_date else date.max),
            "stage": lambda c: c["p"].stage,
            "hours": lambda c: -(c["budget"]["percent"] or 0)}.get(order)
    rows = sorted(cards, key=keyf) if keyf else cards
    return render(request, "studio/projects.html", {
        "view": view, "columns": columns, "rows": rows, "status": status, "who": who, "sort": order,
        "attention": request.GET.get("attention"), "stages": Stage.choices, "count": len(cards)})


@login_required
def project_new(request):
    form = ProjectForm(request.POST or None, initial={"lead_designer": request.user, "start_date": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        project = form.save()
        if request.user not in project.team.all():
            project.team.add(request.user)
        logic.apply_template(project, by=request.user)
        Note.objects.create(project=project, kind=Note.Kind.SYSTEM, author=request.user, body="Project created.")
        messages.success(request, "Project created. Its first tasks are on the list.")
        return redirect("project_detail", pk=project.pk)
    return render(request, "studio/form.html", {"form": form, "title": "New project", "submit": "Create project"})


@login_required
def project_edit(request, pk):
    project = get_project(request, pk)
    form = ProjectForm(request.POST or None, instance=project)
    if request.method == "POST" and form.is_valid():
        old_stage = Project.objects.get(pk=pk).stage
        new_stage = form.cleaned_data["stage"]
        form.instance.stage = old_stage
        form.save()
        if new_stage != old_stage:
            logic.move_stage(project, new_stage, by=request.user)
        project.touch()
        messages.success(request, "Saved.")
        return redirect("project_detail", pk=pk)
    return render(request, "studio/form.html", {"form": form, "title": f"Edit {project}", "submit": "Save",
                                                "cancel": reverse("project_detail", args=[pk])})


def project_ctx(request, project, tab):
    health, reasons = logic.project_health(project)
    return {"project": project, "tab": tab, "health": health, "reasons": reasons,
            "budget": logic.project_budget(project), "stages": Stage.choices,
            "next_milestone": project.milestones.filter(done=False).first(),
            "timer": logic.running_timer(request.user), "today": timezone.localdate()}


@login_required
def project_detail(request, pk):
    project = get_project(request, pk)
    ctx = project_ctx(request, project, "overview")
    open_tasks = project.tasks.filter(status=Task.Status.OPEN).select_related("owner")
    ctx.update({
        "next_steps": open_tasks.filter(waiting_on="").order_by(F("due_date").asc(nulls_last=True), "priority")[:3],
        "stage_tasks": project.tasks.filter(stage=project.stage).select_related("owner").order_by("status", "due_date"),
        "notes": project.notes.select_related("author")[:30],
        "note_form": NoteForm(),
        "ready": logic.ready_to_advance(project),
        "all_contacts": Contact.objects.exclude(kind=Contact.Kind.CLIENT).exclude(pk__in=project.contacts.all()),
    })
    return render(request, "studio/project_overview.html", ctx)


@login_required
def project_tasks(request, pk):
    project = get_project(request, pk)
    ctx = project_ctx(request, project, "tasks")
    tasks = project.tasks.select_related("owner").order_by("status", "stage", "due_date", "priority")
    show = request.GET.get("show", "open")
    if show == "open":
        tasks = tasks.filter(status=Task.Status.OPEN)
    ctx.update({"tasks": tasks, "show": show, "quick": QuickTaskForm()})
    return render(request, "studio/project_tasks.html", ctx)


@login_required
def project_schedule(request, pk):
    project = get_project(request, pk)
    ctx = project_ctx(request, project, "schedule")
    ctx.update({"phase_form": PhaseForm(), "milestone_form": MilestoneForm(),
                "phases": project.phases.all(), "milestones": project.milestones.all()})
    return render(request, "studio/project_schedule.html", ctx)


@login_required
def project_gantt_json(request, pk):
    project = get_project(request, pk)
    items = []
    for ph in project.phases.all():
        items.append({"id": f"phase-{ph.pk}", "name": ph.name, "start": ph.start.isoformat(),
                      "end": ph.end.isoformat(), "progress": 0, "custom_class": "bar-phase"})
    for m in project.milestones.all():
        items.append({"id": f"milestone-{m.pk}", "name": f"\u25C6 {m.name}", "start": m.date.isoformat(),
                      "end": m.date.isoformat(), "progress": 100 if m.done else 0,
                      "custom_class": "bar-milestone-done" if m.done else "bar-milestone"})
    recent = timezone.now() - timedelta(days=14)
    for t in project.tasks.filter(due_date__isnull=False).exclude(status=Task.Status.DONE, completed_at__lt=recent).order_by("due_date"):
        items.append({"id": f"task-{t.pk}", "name": t.title, "start": t.due_date.isoformat(),
                      "end": t.due_date.isoformat(), "progress": 100 if t.is_done else 0,
                      "custom_class": "bar-task-done" if t.is_done else "bar-task"})
    return JsonResponse({"items": items})


@login_required
@require_POST
def gantt_move(request, pk):
    """The Gantt chart sends the new dates after a drag."""
    project = get_project(request, pk)
    try:
        data = json.loads(request.body or "{}")
        kind, oid = data["id"].split("-", 1)
        start = date.fromisoformat(data["start"][:10])
        end = date.fromisoformat(data["end"][:10])
    except (KeyError, ValueError):
        return JsonResponse({"ok": False}, status=400)
    if kind == "phase":
        ph = get_object_or_404(Phase, pk=oid, project=project)
        ph.start, ph.end = start, max(start, end)
        ph.save()
    elif kind == "milestone":
        m = get_object_or_404(Milestone, pk=oid, project=project)
        m.date = start
        m.save()
    elif kind == "task":
        t = get_object_or_404(Task, pk=oid, project=project)
        t.due_date = start
        t.save(update_fields=["due_date"])
    else:
        return JsonResponse({"ok": False}, status=400)
    project.touch()
    return JsonResponse({"ok": True})


@login_required
@require_POST
def phase_add(request, pk):
    project = get_project(request, pk)
    form = PhaseForm(request.POST)
    if form.is_valid():
        ph = form.save(commit=False)
        ph.project = project
        ph.save()
        project.touch()
    else:
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
    return redirect("project_schedule", pk=pk)


@login_required
def phase_edit(request, pk, phase_id):
    """Change a phase's name or dates without dragging (phones, or exact dates)."""
    project = get_project(request, pk)
    ph = get_object_or_404(Phase, pk=phase_id, project=project)
    form = PhaseForm(request.POST or None, instance=ph)
    if request.method == "POST" and form.is_valid():
        form.save()
        project.touch()
        return redirect("project_schedule", pk=pk)
    return render(request, "studio/form.html", {"form": form, "title": f"Phase: {ph.name}", "submit": "Save",
                                                "cancel": reverse("project_schedule", args=[pk])})


@login_required
def milestone_edit(request, pk, milestone_id):
    project = get_project(request, pk)
    m = get_object_or_404(Milestone, pk=milestone_id, project=project)
    form = MilestoneForm(request.POST or None, instance=m)
    if request.method == "POST" and form.is_valid():
        form.save()
        project.touch()
        return redirect("project_schedule", pk=pk)
    return render(request, "studio/form.html", {"form": form, "title": f"Milestone: {m.name}", "submit": "Save",
                                                "cancel": reverse("project_schedule", args=[pk])})


@login_required
@require_POST
def phase_delete(request, pk, phase_id):
    project = get_project(request, pk)
    get_object_or_404(Phase, pk=phase_id, project=project).delete()
    return redirect("project_schedule", pk=pk)


@login_required
@require_POST
def milestone_add(request, pk):
    project = get_project(request, pk)
    form = MilestoneForm(request.POST)
    if form.is_valid():
        m = form.save(commit=False)
        m.project = project
        m.save()
        project.touch()
    else:
        messages.error(request, "A milestone needs a name and a date.")
    return back(request, reverse("project_schedule", args=[pk]))


@login_required
@require_POST
def milestone_toggle(request, pk, milestone_id):
    project = get_project(request, pk)
    m = get_object_or_404(Milestone, pk=milestone_id, project=project)
    m.done = not m.done
    m.save(update_fields=["done"])
    project.touch()
    return back(request, reverse("project_schedule", args=[pk]))


@login_required
@require_POST
def milestone_delete(request, pk, milestone_id):
    project = get_project(request, pk)
    get_object_or_404(Milestone, pk=milestone_id, project=project).delete()
    return redirect("project_schedule", pk=pk)


@login_required
def project_stage(request, pk):
    """Move to a stage. Moving forward past open tasks asks first."""
    project = get_project(request, pk)
    try:
        new_stage = int(request.POST.get("stage") or request.GET.get("stage"))
        Stage(new_stage)
    except (TypeError, ValueError):
        return redirect("project_detail", pk=pk)
    blockers = logic.open_tasks_before(project, new_stage) if new_stage > project.stage else Task.objects.none()
    if request.method == "POST" and (not blockers.exists() or request.POST.get("confirm")):
        made = logic.move_stage(project, new_stage, by=request.user)
        msg = f"Moved to {Stage(new_stage).label}."
        if made:
            msg += f" {len(made)} new task{'s' if len(made) != 1 else ''} added."
        messages.success(request, msg)
        return back(request, reverse("project_detail", args=[pk]))
    return render(request, "studio/stage_confirm.html", {"project": project, "new_stage": new_stage,
                                                         "new_label": Stage(new_stage).label, "blockers": blockers})


@login_required
@require_POST
def project_note(request, pk):
    project = get_project(request, pk)
    form = NoteForm(request.POST)
    if form.is_valid():
        note = form.save(commit=False)
        note.project = project
        note.author = request.user
        note.save()
        project.touch()
    return redirect(reverse("project_detail", args=[pk]) + "#notes")


@login_required
def project_time(request, pk):
    project = get_project(request, pk)
    ctx = project_ctx(request, project, "time")
    entries = project.time_entries.select_related("user", "fee_line", "task")
    if not sees_money(request.user):
        entries = entries.filter(user=request.user)
    ctx.update({"entries": entries[:200], "usage": [logic.line_usage(l) for l in project.fee_lines.select_related("service")]})
    return render(request, "studio/project_time.html", ctx)


@login_required
def project_fees(request, pk):
    money_only(request)
    project = get_project(request, pk)
    ctx = project_ctx(request, project, "fees")
    lines = project.fee_lines.select_related("service").prefetch_related("installments")
    ctx.update({"usage": [logic.line_usage(l) for l in lines], "form": FeeLineForm(),
                "inst_form": InstallmentForm()})
    return render(request, "studio/project_fees.html", ctx)


@login_required
def fee_line_edit(request, pk, line_id=None):
    money_only(request)
    project = get_project(request, pk)
    line = get_object_or_404(FeeLine, pk=line_id, project=project) if line_id else None
    form = FeeLineForm(request.POST or None, instance=line)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.project = project
        obj.save()
        messages.success(request, "Fee line saved. Rates on time already logged stay as they were.")
        return redirect("project_fees", pk=pk)
    return render(request, "studio/form.html", {"form": form, "title": "Fee line", "submit": "Save",
                                                "cancel": reverse("project_fees", args=[pk])})


@login_required
@require_POST
def installment_add(request, pk, line_id):
    money_only(request)
    project = get_project(request, pk)
    line = get_object_or_404(FeeLine, pk=line_id, project=project)
    form = InstallmentForm(request.POST)
    if form.is_valid():
        inst = form.save(commit=False)
        inst.fee_line = line
        inst.save()
    return redirect("project_fees", pk=pk)


@login_required
@require_POST
def installment_toggle(request, pk, inst_id):
    money_only(request)
    project = get_project(request, pk)
    inst = get_object_or_404(Installment, pk=inst_id, fee_line__project=project)
    inst.invoiced = not inst.invoiced
    inst.save(update_fields=["invoiced"])
    return redirect("project_fees", pk=pk)

# ---------------------------------------------------------------- tasks


@login_required
def tasks(request):
    who = request.GET.get("who", "me")
    show = request.GET.get("show", "open")
    qs = Task.objects.select_related("project", "owner")
    vis = visible_projects(request.user)
    qs = qs.filter(Q(project__in=vis) | Q(project__isnull=True, owner=request.user) | Q(project__isnull=True, created_by=request.user))
    if who == "me":
        qs = qs.filter(owner=request.user)
    elif who == "waiting":
        qs = qs.exclude(waiting_on="")
    if show == "open":
        qs = qs.filter(status=Task.Status.OPEN)
    else:
        qs = qs.filter(status=Task.Status.DONE).order_by("-completed_at")
    return render(request, "studio/tasks.html", {"tasks": qs[:300], "who": who, "show": show, "quick": QuickTaskForm(),
                                                 "today": timezone.localdate()})


@login_required
def task_edit(request, pk=None):
    task = get_object_or_404(Task, pk=pk) if pk else None
    if task and task.project_id and not can_see_project(request.user, task.project):
        raise Http404
    initial = {"owner": request.user}
    if not task and request.GET.get("project"):
        p = get_project(request, request.GET["project"])
        initial.update({"project": p, "stage": p.stage})
    form = TaskForm(request.POST or None, instance=task, initial=initial, projects=visible_projects(request.user))
    if request.method == "POST" and form.is_valid():
        t = form.save(commit=False)
        if not t.pk:
            t.created_by = request.user
        if not t.waiting_on:
            t.follow_up_date = None
        t.save()
        if t.project_id:
            t.project.touch()
        messages.success(request, "Task saved.")
        return back(request, reverse("project_tasks", args=[t.project_id]) if t.project_id else reverse("tasks"))
    return render(request, "studio/form.html", {"form": form, "title": "Edit task" if task else "New task",
                                                "submit": "Save task", "delete_url": reverse("task_delete", args=[task.pk]) if task else None})


@login_required
@require_POST
def task_quick_add(request):
    form = QuickTaskForm(request.POST)
    project = None
    if request.POST.get("project"):
        project = get_project(request, request.POST["project"])
    if form.is_valid():
        Task.objects.create(title=form.cleaned_data["title"], due_date=form.cleaned_data["due_date"],
                            project=project, stage=project.stage if project else None,
                            owner=request.user, created_by=request.user)
        if project:
            project.touch()
    return back(request, reverse("tasks"))


@login_required
@require_POST
def task_toggle(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if task.project_id and not can_see_project(request.user, task.project):
        raise Http404
    if task.is_done:
        logic.reopen_task(task)
    else:
        nxt = logic.complete_task(task, by=request.user)
        if nxt and not is_htmx(request):
            messages.info(request, f"Repeats: next one is due {nxt.due_date:%m/%d}.")
    if is_htmx(request):
        task.refresh_from_db()
        return render(request, "studio/_task_row.html", {"t": task, "today": timezone.localdate(),
                                                          "show_project": request.POST.get("show_project") == "1"})
    return back(request, reverse("tasks"))


@login_required
@require_POST
def task_snooze(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if task.project_id and not can_see_project(request.user, task.project):
        raise Http404
    days = max(1, min(int(request.POST.get("days", 2) or 2), 60))
    base = timezone.localdate()
    if task.waiting_on:
        task.follow_up_date = base + timedelta(days=days)
        task.save(update_fields=["follow_up_date"])
    else:
        task.due_date = base + timedelta(days=days)
        task.save(update_fields=["due_date"])
    return back(request, reverse("today"))


@login_required
@require_POST
def task_delete(request, pk):
    task = get_object_or_404(Task, pk=pk)
    if task.project_id and not can_see_project(request.user, task.project):
        raise Http404
    pid = task.project_id
    task.delete()
    messages.success(request, "Task deleted.")
    return redirect("project_tasks", pk=pid) if pid else redirect("tasks")

# ---------------------------------------------------------------- time


@login_required
@require_POST
def timer_start(request):
    project = get_project(request, request.POST.get("project"))
    line = None
    if request.POST.get("fee_line"):
        line = get_object_or_404(FeeLine, pk=request.POST["fee_line"], project=project)
    task = None
    if request.POST.get("task"):
        task = get_object_or_404(Task, pk=request.POST["task"], project=project)
    entry, stopped = logic.start_timer(request.user, project, fee_line=line, task=task,
                                       note=(request.POST.get("note") or (task.title if task else ""))[:500])
    if stopped:
        messages.info(request, f"Stopped the timer on {stopped.project} at {stopped.minutes // 60}:{stopped.minutes % 60:02d}.")
    return back(request, reverse("project_detail", args=[project.pk]))


@login_required
@require_POST
def timer_stop(request):
    entry = logic.running_timer(request.user)
    if entry:
        logic.stop_timer(entry)
        if request.POST.get("note") is not None and request.POST.get("note").strip():
            entry.note = request.POST["note"].strip()[:500]
            entry.save(update_fields=["note"])
        messages.success(request, f"Logged {entry.minutes // 60}:{entry.minutes % 60:02d} on {entry.project}.")
    return back(request, reverse("today"))


def week_start(d):
    return d - timedelta(days=d.weekday())


@login_required
def timesheet(request):
    try:
        anchor = date.fromisoformat(request.GET.get("week", ""))
    except ValueError:
        anchor = timezone.localdate()
    start = week_start(anchor)
    days = [start + timedelta(days=i) for i in range(7)]
    person = request.user
    people = None
    if sees_money(request.user):
        from .forms import active_users
        people = active_users()
        if request.GET.get("user"):
            person = get_object_or_404(people, pk=request.GET["user"])
    entries = (TimeEntry.objects.filter(user=person, date__gte=days[0], date__lte=days[-1])
               .select_related("project", "fee_line", "task").order_by("date", "created_at"))
    by_day = []
    total = 0
    for d in days:
        es = [e for e in entries if e.date == d]
        mins = sum(e.minutes for e in es)
        total += mins
        by_day.append({"date": d, "entries": es, "minutes": mins})
    return render(request, "studio/timesheet.html", {
        "days": by_day, "start": start, "prev": start - timedelta(days=7), "next": start + timedelta(days=7),
        "total": total, "person": person, "people": people,
        "billable": sum(e.minutes for e in entries if e.billable),
        "nonbillable": sum(e.minutes for e in entries if not e.billable)})


@login_required
def time_edit(request, pk=None):
    entry = get_object_or_404(TimeEntry, pk=pk) if pk else None
    can_pick = sees_money(request.user)
    if entry:
        if entry.user != request.user and not can_pick:
            raise Http404
        if entry.locked:
            messages.error(request, "This time is billed and locked. Ask the owner to correct it in Admin.")
            return redirect("timesheet")
        if entry.running:
            messages.error(request, "Stop the timer before editing this entry.")
            return redirect("timesheet")
    initial = {"date": timezone.localdate(), "user": request.user}
    if not entry and request.GET.get("project"):
        p = get_project(request, request.GET["project"])
        line = logic.default_fee_line(p)
        initial.update({"project": p, "fee_line": line, "billable": line.default_billable() if line else False})
    if not entry and request.GET.get("date"):
        try:
            initial["date"] = date.fromisoformat(request.GET["date"])
        except ValueError:
            pass
    original = (entry.user_id, entry.fee_line_id) if entry else (None, None)
    form = TimeEntryForm(request.POST or None, instance=entry, initial=initial,
                         projects=visible_projects(request.user), can_pick_user=can_pick)
    if request.method == "POST" and form.is_valid():
        e = form.save(commit=False)
        if not can_pick or not form.cleaned_data.get("user"):
            e.user_id = original[0] or request.user.pk
        e.minutes = logic.round_minutes(form.cleaned_data["duration"])
        e.stage = e.stage or e.project.stage
        changed_rate = not entry or original != (e.user_id, e.fee_line_id)
        if changed_rate:
            logic.snapshot(e)
        e.save()
        e.project.touch()
        messages.success(request, f"Saved {e.minutes // 60}:{e.minutes % 60:02d} on {e.project}.")
        return back(request, reverse("timesheet") + f"?week={e.date.isoformat()}")
    return render(request, "studio/time_form.html", {"form": form, "entry": entry})


@login_required
def time_fee_lines(request):
    """Fee line and task choices for the project picked on the time form."""
    project = get_project(request, request.GET.get("project"))
    lines = project.fee_lines.select_related("service")
    default = logic.default_fee_line(project)
    return render(request, "studio/_time_choices.html", {"lines": lines, "default": default,
                                                          "tasks": project.tasks.filter(status=Task.Status.OPEN)})


@login_required
@require_POST
def time_delete(request, pk):
    entry = get_object_or_404(TimeEntry, pk=pk)
    if entry.user != request.user and not sees_money(request.user):
        raise Http404
    if entry.locked:
        messages.error(request, "Billed time is locked.")
    else:
        entry.delete()
        messages.success(request, "Deleted.")
    return back(request, reverse("timesheet"))

# ---------------------------------------------------------------- billing


@login_required
def billing(request):
    money_only(request)
    status = request.GET.get("status", "unbilled")
    if status not in ("unbilled", "approved"):
        status = "unbilled"
    entries = (TimeEntry.objects.filter(status=status, running=False, billable=True)
               .select_related("project__client", "fee_line", "user", "task").order_by("date"))
    if request.GET.get("until"):
        try:
            entries = entries.filter(date__lte=date.fromisoformat(request.GET["until"]))
        except ValueError:
            pass
    groups = logic.unbilled_groups(entries)
    total = sum((g["amount"] for g in groups), Decimal("0.00"))
    hours = sum((g["hours"] for g in groups), Decimal("0"))
    nonbill = TimeEntry.objects.filter(status="unbilled", running=False, billable=False).count()
    return render(request, "studio/billing.html", {"groups": groups, "status": status, "total": total, "hours": hours,
                                                   "until": request.GET.get("until", ""), "nonbillable": nonbill})


def picked_entries(request, status):
    ids = [i for i in request.POST.getlist("ids") if i.isdigit()]
    return TimeEntry.objects.filter(pk__in=ids, status=status, running=False)


@login_required
@require_POST
def billing_approve(request):
    money_only(request)
    n = picked_entries(request, TimeEntry.Status.UNBILLED).update(status=TimeEntry.Status.APPROVED)
    messages.success(request, f"Approved {n} entr{'ies' if n != 1 else 'y'}. They are on the Approved tab, ready for QuickBooks.")
    return redirect(reverse("billing") + "?status=approved")


@login_required
@require_POST
def billing_unapprove(request):
    money_only(request)
    n = picked_entries(request, TimeEntry.Status.APPROVED).update(status=TimeEntry.Status.UNBILLED)
    messages.success(request, f"Moved {n} back to unbilled.")
    return redirect("billing")


@login_required
@require_POST
def billing_mark_billed(request):
    money_only(request)
    ref = (request.POST.get("invoice_ref") or "").strip()[:60]
    if not ref:
        messages.error(request, "Type the QuickBooks invoice number first.")
        return redirect(reverse("billing") + "?status=approved")
    n = picked_entries(request, TimeEntry.Status.APPROVED).update(status=TimeEntry.Status.BILLED, invoice_ref=ref)
    messages.success(request, f"Marked {n} entr{'ies' if n != 1 else 'y'} billed on invoice {ref}. They are now locked.")
    return redirect(reverse("billing") + "?status=approved")


@login_required
def billing_summary(request):
    """A clean page to type a QuickBooks invoice from. One project at a time."""
    money_only(request)
    project = get_project(request, request.GET.get("project"))
    status = request.GET.get("status", "approved")
    entries = (project.time_entries.filter(status=status, running=False, billable=True)
               .select_related("fee_line", "user").order_by("date"))
    groups = logic.unbilled_groups(entries)
    total = sum((g["amount"] for g in groups), Decimal("0.00"))
    return render(request, "studio/billing_summary.html", {"project": project, "groups": groups, "total": total,
                                                           "status": status, "today": timezone.localdate()})

# ---------------------------------------------------------------- leads


@login_required
def leads(request):
    show = request.GET.get("show", "open")
    qs = Lead.objects.select_related("owner", "project")
    if show == "open":
        qs = qs.filter(status__in=[Lead.Status.NEW, Lead.Status.PHONE_BOOKED, Lead.Status.PHONE_DONE])
    return render(request, "studio/leads.html", {"leads": qs, "show": show, "today": timezone.localdate()})


@login_required
def lead_edit(request, pk=None):
    lead = get_object_or_404(Lead, pk=pk) if pk else None
    form = LeadForm(request.POST or None, instance=lead,
                    initial={"owner": request.user, "source": Lead.Source.REFERRAL,
                             "follow_up_date": timezone.localdate() + timedelta(days=1)})
    if lead and lead.status == Lead.Status.CONVERTED:
        form.fields["status"].choices = Lead.Status.choices
    if request.method == "POST" and form.is_valid():
        lead = form.save()
        messages.success(request, "Lead saved.")
        return redirect("lead_detail", pk=lead.pk)
    return render(request, "studio/form.html", {"form": form, "title": f"Edit {lead}" if lead else "New lead",
                                                "submit": "Save lead"})


@login_required
def lead_detail(request, pk):
    lead = get_object_or_404(Lead, pk=pk)
    if request.method == "POST":
        body = (request.POST.get("body") or "").strip()
        if body:
            Note.objects.create(lead=lead, author=request.user, body=body,
                                kind=request.POST.get("kind") if request.POST.get("kind") in ("note", "call", "meeting") else "note")
        if request.POST.get("status") in (Lead.Status.NEW, Lead.Status.PHONE_BOOKED, Lead.Status.PHONE_DONE, Lead.Status.CLOSED):
            lead.status = request.POST["status"]
            lead.save(update_fields=["status"])
        if request.POST.get("follow_up_date") is not None:
            try:
                lead.follow_up_date = date.fromisoformat(request.POST["follow_up_date"]) if request.POST["follow_up_date"] else None
                lead.save(update_fields=["follow_up_date"])
            except ValueError:
                pass
        return redirect("lead_detail", pk=pk)
    return render(request, "studio/lead_detail.html", {"lead": lead, "activity": lead.activity.select_related("author"),
                                                       "statuses": Lead.Status.choices})


@login_required
def lead_convert(request, pk):
    lead = get_object_or_404(Lead, pk=pk)
    if lead.project_id:
        return redirect("project_detail", pk=lead.project_id)
    form = ConvertLeadForm(request.POST or None, initial={
        "project_name": f"{lead.name.split()[-1] if lead.name.split() else lead.name} {lead.project_type}".strip()[:160],
        "lead_designer": lead.owner or request.user})
    if request.method == "POST" and form.is_valid():
        client = Contact.objects.filter(kind=Contact.Kind.CLIENT, email__iexact=lead.email).first() if lead.email else None
        if not client:
            client = Contact.objects.create(name=lead.name, email=lead.email, phone=lead.phone, address=lead.address,
                                            kind=Contact.Kind.CLIENT)
        project = Project.objects.create(
            name=form.cleaned_data["project_name"], client=client, address=lead.address,
            template=form.cleaned_data["template"], stage=form.cleaned_data["stage"],
            lead_designer=form.cleaned_data["lead_designer"], start_date=timezone.localdate(),
            description="\n".join(x for x in [lead.project_type, lead.message, lead.notes] if x))
        project.team.add(form.cleaned_data["lead_designer"])
        logic.apply_template(project, by=request.user)
        lead.project = project
        lead.status = Lead.Status.CONVERTED
        lead.save(update_fields=["project", "status"])
        lead.activity.update(project=project)
        Note.objects.create(project=project, kind=Note.Kind.SYSTEM, author=request.user,
                            body=f"Created from lead ({lead.get_source_display()}).")
        messages.success(request, "Project created from the lead.")
        return redirect("project_detail", pk=project.pk)
    return render(request, "studio/form.html", {"form": form, "title": f"Make {lead} a project",
                                                "submit": "Create project", "intro": "This creates the client contact, "
                                                "the project with its template's fee lines, and the first stage's tasks."})


def intake(request):
    """The public form. Linked from the TPLI website. No login."""
    from .throttle import allow
    form = IntakeForm(request.POST or None)
    if request.method == "POST":
        if not allow(request, "intake", limit=5, window=3600):
            return HttpResponse("Too many requests. Please call us instead.", status=429)
        if form.is_valid():
            lead = form.save(commit=False)
            lead.source = Lead.Source.WEBSITE
            lead.follow_up_date = timezone.localdate()
            lead.save()
            return redirect("intake_thanks")
    return render(request, "studio/intake.html", {"form": form})


def intake_thanks(request):
    return render(request, "studio/intake.html", {"thanks": True})

# ---------------------------------------------------------------- contacts


def contact_search(q, kind):
    qs = Contact.objects.all()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(company__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q))
    if kind:
        qs = qs.filter(kind=kind)
    return qs


@login_required
def contacts(request):
    q = request.GET.get("q", "").strip()
    kind = request.GET.get("kind", "")
    qs = contact_search(q, kind)
    return render(request, "studio/contacts.html", {"contacts": qs[:500], "total": qs.count(), "q": q, "kind": kind,
                                                    "kinds": Contact.Kind.choices})


@login_required
@require_POST
def contacts_bulk(request):
    """Change many contacts at once: the ticked ones, or every contact matching the search."""
    from .models import Suppression
    back = request.POST.get("back", "")
    back = back if back.startswith("/contacts/") and not back.startswith("//") else reverse("contacts")
    if request.POST.get("scope") == "all":
        qs = contact_search(request.POST.get("q", "").strip(), request.POST.get("kind", ""))
    else:
        ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()]
        qs = Contact.objects.filter(pk__in=ids)
    action = request.POST.get("action", "")
    n = qs.count()
    if not n:
        messages.error(request, "Tick at least one contact first.")
        return redirect(back)
    if action == "newsletter_on":
        blocked = set(Suppression.objects.values_list("email", flat=True))
        ok = [c.pk for c in qs.only("pk", "email") if c.email and c.email.strip().lower() not in blocked]
        done = Contact.objects.filter(pk__in=ok).update(newsletter_opt_in=True)
        msg = f"Signed up {done} for the newsletter."
        if n - done:
            msg += f" Left out {n - done}: no email address, or they unsubscribed before."
        messages.success(request, msg)
    elif action == "newsletter_off":
        messages.success(request, f"Took {qs.update(newsletter_opt_in=False)} off the newsletter.")
    elif action.startswith("kind:") and action[5:] in Contact.Kind.values:
        label = Contact.Kind(action[5:]).label
        messages.success(request, f"Changed {qs.update(kind=action[5:])} to {label}.")
    elif action == "delete":
        owner_or_admin(request)
        busy = qs.filter(client_projects__isnull=False).distinct()
        kept = busy.count()
        qs.exclude(pk__in=busy.values("pk")).delete()
        msg = f"Deleted {n - kept}."
        if kept:
            msg += f" Kept {kept} who are the client on a project."
        messages.success(request, msg)
    else:
        messages.error(request, "Pick what to change.")
    return redirect(back)


@login_required
def contact_edit(request, pk=None):
    contact = get_object_or_404(Contact, pk=pk) if pk else None
    form = ContactForm(request.POST or None, instance=contact,
                       initial={"kind": request.GET.get("kind", Contact.Kind.CLIENT)})
    if request.method == "POST" and form.is_valid():
        c = form.save()
        if request.GET.get("project"):
            p = get_project(request, request.GET["project"])
            if c.kind != Contact.Kind.CLIENT:
                p.contacts.add(c)
            return redirect("project_detail", pk=p.pk)
        messages.success(request, "Contact saved.")
        return redirect("contact_detail", pk=c.pk)
    return render(request, "studio/form.html", {"form": form, "title": f"Edit {contact}" if contact else "New contact",
                                                "submit": "Save contact"})


@login_required
def contact_detail(request, pk):
    contact = get_object_or_404(Contact, pk=pk)
    vis = visible_projects(request.user)
    projects_ = vis.filter(Q(client=contact) | Q(contacts=contact)).distinct()
    from .models import Suppression
    unsub = Suppression.objects.filter(email=contact.email.strip().lower()).first() if contact.email else None
    return render(request, "studio/contact_detail.html", {"contact": contact, "projects": projects_, "unsub": unsub})


@login_required
@require_POST
def project_contact_add(request, pk):
    project = get_project(request, pk)
    c = get_object_or_404(Contact, pk=request.POST.get("contact"))
    project.contacts.add(c)
    return redirect(reverse("project_detail", args=[pk]) + "#people")


@login_required
@require_POST
def project_contact_remove(request, pk, contact_id):
    project = get_project(request, pk)
    project.contacts.remove(contact_id)
    return redirect(reverse("project_detail", args=[pk]) + "#people")

# ---------------------------------------------------------------- calendar feed and settings


def ics_escape(s):
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def calendar_feed(request, token):
    """A private calendar of one person's due dates and their projects' milestones. Google Calendar subscribes to it."""
    from .models import Profile
    p = Profile.objects.filter(calendar_token=token, user__is_active=True).select_related("user").first()
    if not p or len(token) < 20:
        raise Http404
    user = p.user
    since = timezone.localdate() - timedelta(days=30)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TPLI Studio//EN", "X-WR-CALNAME:TPLI Studio",
             "CALSCALE:GREGORIAN"]
    stamp = timezone.now().strftime("%Y%m%dT%H%M%SZ")
    host = request.get_host()

    def event(uid, day, summary, desc=""):
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}@{host}", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
                      f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}", f"SUMMARY:{ics_escape(summary)}",
                      f"DESCRIPTION:{ics_escape(desc)}", "TRANSP:TRANSPARENT", "END:VEVENT"])
    for t in Task.objects.filter(owner=user, status=Task.Status.OPEN, due_date__gte=since).select_related("project"):
        event(f"task-{t.pk}", t.due_date, f"{t.title}" + (f" ({t.project})" if t.project_id else ""), t.notes)
    for m in Milestone.objects.filter(project__in=visible_projects(user), date__gte=since,
                                      project__status=Project.Status.ACTIVE).select_related("project"):
        event(f"milestone-{m.pk}", m.date, f"\u25C6 {m.name} ({m.project})")
    lines.append("END:VCALENDAR")
    return HttpResponse("\r\n".join(lines) + "\r\n", content_type="text/calendar; charset=utf-8")


@login_required
@require_POST
def set_theme(request):
    """Switch light/dark. Saved on the profile (follows you to every device) and in a cookie (login page)."""
    theme = "dark" if request.POST.get("theme") == "dark" else "light"
    if request.user.is_authenticated:
        p = profile(request.user)
        if p.theme != theme:
            p.theme = theme
            p.save(update_fields=["theme"])
    if request.headers.get("X-Requested-With") == "fetch":
        resp = HttpResponse(status=204)
    else:
        nxt = request.POST.get("next") or "/"
        resp = redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")
    resp.set_cookie("theme", theme, max_age=365 * 24 * 3600, samesite="Lax", secure=request.is_secure())
    return resp


@login_required
def settings_page(request):
    p = profile(request.user)
    if request.method == "POST" and request.POST.get("reset_calendar"):
        from .models import new_token
        p.calendar_token = new_token()
        p.save(update_fields=["calendar_token"])
        messages.success(request, "New calendar link made. The old one no longer works.")
        return redirect("settings")
    from django.conf import settings as dj
    feed = f"{dj.STUDIO_BASE_URL}{reverse('calendar_feed', args=[p.calendar_token])}"
    return render(request, "studio/settings.html", {"feed": feed, "intake_url": f"{dj.STUDIO_BASE_URL}{reverse('intake')}",
                                                    "is_owner": sees_everything(request.user)})


@login_required
def changelog(request):
    from pathlib import Path
    from django.conf import settings as dj
    text = (Path(dj.BASE_DIR) / "CHANGELOG.md").read_text() if (Path(dj.BASE_DIR) / "CHANGELOG.md").exists() else ""
    return render(request, "studio/changelog.html", {"text": text})



# ---------------------------------------------------------------- contacts import


def owner_or_admin(request):
    if not sees_everything(request.user):
        raise PermissionDenied


@login_required
def contacts_import(request):
    """Step 1: pick a CSV file."""
    from . import importer
    owner_or_admin(request)
    error = ""
    if request.method == "POST":
        f = request.FILES.get("file")
        if not f:
            error = "Choose a CSV file first."
        elif not f.name.lower().endswith((".csv", ".txt")):
            error = "That is not a CSV file. In Excel or Google Sheets, use File, then Download or Save as, then CSV."
        else:
            try:
                headers, rows = importer.read_csv(f.read(importer.MAX_BYTES + 1))
            except ValueError as e:
                error = str(e)
            else:
                request.session["contact_import"] = {"file": f.name[:120], "headers": headers, "rows": rows}
                return redirect("contacts_import_map")
    return render(request, "studio/contacts_import.html", {"step": 1, "error": error})


@login_required
def contacts_import_map(request):
    """Step 2: match each column to a portal field, check the preview, then import."""
    from . import importer
    owner_or_admin(request)
    data = request.session.get("contact_import")
    if not data:
        return redirect("contacts_import")
    headers, rows = data["headers"], data["rows"]
    errors = []
    if request.method == "POST":
        picks = [request.POST.get(f"col{i}", "") for i in range(len(headers))]
        picks = [p if p in importer.FIELD_KEYS else "" for p in picks]
        default_kind = request.POST.get("default_kind") if request.POST.get("default_kind") in Contact.Kind.values else "client"
        duplicates = "fill" if request.POST.get("duplicates") == "fill" else "skip"
        used = [p for p in picks if p and p != "notes"]
        dupes = sorted({p for p in used if used.count(p) > 1})
        if dupes:
            labels = dict(importer.FIELDS)
            errors.append("Each field can be picked once. Picked more than once: " + ", ".join(labels[d] for d in dupes) + ".")
        if not {"name", "first_name", "last_name", "company", "email"} & set(picks):
            errors.append("Pick at least one column for the name (or first and last name), company or email.")
        if not errors and not request.POST.get("preview"):
            mapping = {i: p for i, p in enumerate(picks) if p}
            result = importer.run_import(headers, rows, mapping, default_kind, duplicates)
            del request.session["contact_import"]
            return render(request, "studio/contacts_import.html", {"step": 3, "result": result, "file": data["file"],
                                                                  "total": len(rows)})
        guesses = picks
    else:
        guesses = [importer.guess_field(h) for h in headers]
        # A column named just "Name" next to First/Last is usually a duplicate; prefer the split columns.
        seen = set()
        for i, g in enumerate(guesses):
            if g and g != "notes" and g in seen:
                guesses[i] = ""
            seen.add(g)
    columns = []
    for i, h in enumerate(headers):
        samples = [r[i] for r in rows[:3] if r[i].strip()]
        columns.append({"i": i, "header": h, "guess": guesses[i], "samples": samples})
    preview = []
    if not errors:
        mapping = {i: g for i, g in enumerate(guesses) if g}
        for r in rows[:5]:
            preview.append(importer.build_contact(r, mapping, "client")[0])
    return render(request, "studio/contacts_import.html", {
        "step": 2, "file": data["file"], "total": len(rows), "columns": columns, "fields": importer.FIELDS,
        "errors": errors, "preview": preview, "kinds": Contact.Kind.choices,
        "default_kind": request.POST.get("default_kind", "client"), "duplicates": request.POST.get("duplicates", "skip")})


@login_required
@require_POST
def contacts_import_cancel(request):
    request.session.pop("contact_import", None)
    return redirect("contacts")

# ---------------------------------------------------------------- calendar


def _parse_month(value, fallback):
    try:
        y, m = value.split("-")[:2]
        return date(int(y), int(m), 1)
    except (ValueError, AttributeError):
        return fallback


@login_required
def calendar_mini(request):
    """The sidebar month, swapped in place when someone pages to another month."""
    from .calendar_data import month_grid
    today_ = timezone.localdate()
    first = _parse_month(request.GET.get("month"), today_.replace(day=1))
    cal = month_grid(first.year, first.month, visible_projects(request.user), today_)
    return render(request, "studio/_minical.html", {"cal": cal, "today": today_})


@login_required
def calendar_day(request, day=None):
    from .calendar_data import KINDS, events_between
    today_ = timezone.localdate()
    try:
        d = date.fromisoformat(day) if day else today_
    except ValueError:
        raise Http404
    vis = visible_projects(request.user)
    events = events_between(vis, d, d + timedelta(days=14))
    tasks_due = (Task.objects.filter(due_date=d, status=Task.Status.OPEN)
                 .filter(Q(project__in=vis) | Q(project__isnull=True, owner=request.user))
                 .select_related("project", "owner").order_by("priority"))
    ahead = [(x, events[x]) for x in sorted(events) if x > d]
    return render(request, "studio/calendar_day.html", {
        "day": d, "today": today_, "events": events.get(d, []), "tasks_due": tasks_due, "ahead": ahead[:12],
        "prev": d - timedelta(days=1), "next": d + timedelta(days=1), "kinds": KINDS,
        "month": d.replace(day=1)})
