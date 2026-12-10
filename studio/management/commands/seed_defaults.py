"""Starter rate card, firm settings and project templates. Safe to run on every start:
it only adds what is missing and never changes anything Amy has edited."""
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from studio.logic import ensure_profiles
from studio.models import FeeKind, FirmSettings, ProjectTemplate, Service, TemplateFeeLine, TemplateTask

L, A = TemplateTask.Owner.LEAD, TemplateTask.Owner.ADMIN

# (stage, title, days after the stage starts, owner, priority 1 high / 2 normal, repeat)
CONSULT_TASKS = [
    (3, "Confirm the consult date and send directions", 1, A, 2, ""),
    (3, "Prepare for the consult: photos, questions, measurements list", 2, L, 2, ""),
]
DESIGN_TASKS = CONSULT_TASKS + [
    (4, "Draft the proposal and fee schedule", 2, L, 1, ""),
    (4, "Send the proposal", 3, L, 1, ""),
    (4, "Follow up on the proposal", 7, A, 2, ""),
    (5, "Send the client agreement", 1, A, 1, ""),
    (5, "Collect the signed agreement and retainer", 5, A, 1, ""),
    (6, "Site measure and existing conditions", 5, L, 2, ""),
    (6, "Concept and space plan", 14, L, 2, ""),
    (6, "First pass at product sourcing", 14, L, 2, ""),
    (7, "Schedule the design presentation", 2, A, 2, ""),
    (7, "Present the design to the client", 5, L, 1, ""),
    (7, "Log the client's revision requests", 6, L, 2, ""),
    (8, "Final design presentation", 5, L, 1, ""),
    (8, "Get client sign-off on final selections", 7, L, 1, ""),
    (9, "Prepare the order list and quotes", 3, L, 2, ""),
    (9, "Collect client approval and deposits for orders", 5, A, 1, ""),
    (9, "Place orders", 7, A, 1, ""),
    (9, "Set up deliveries with the receiver", 10, A, 2, ""),
    (10, "Plan install day", 14, L, 2, ""),
    (11, "Punch list walk-through", 3, L, 1, ""),
    (11, "Send the final invoice", 5, A, 1, ""),
    (11, "Book professional photos", 14, A, 3, ""),
    (11, "Ask for a review and referrals", 14, A, 2, ""),
    (11, "Close the project", 21, L, 2, ""),
]
OVERSIGHT_TASKS = DESIGN_TASKS + [
    (10, "Coordinate the contractor schedule", 3, L, 1, ""),
    (10, "Weekly site check", 7, L, 2, "weekly"),
]

TEMPLATES = [
    ("Consult only", "In-person consult with no design work booked yet.", CONSULT_TASKS,
     [(FeeKind.FIXED, "Consultation", "In-person consult", Decimal("249.00"), None)]),
    ("Full design (hourly)", "Design billed by the hour, from consult to install.", DESIGN_TASKS,
     [(FeeKind.FIXED, "Consultation", "In-person consult", Decimal("249.00"), None),
      (FeeKind.HOURLY, "Design", "Design hours", None, None)]),
    ("Design + project oversight", "Hourly design plus hourly oversight while contractors work.", OVERSIGHT_TASKS,
     [(FeeKind.FIXED, "Consultation", "In-person consult", Decimal("249.00"), None),
      (FeeKind.HOURLY, "Design", "Design hours", None, None),
      (FeeKind.HOURLY, "Project oversight", "Project oversight hours", None, None)]),
]

SERVICES = [("Design", True, 1), ("Project oversight", True, 2), ("Consultation", True, 3), ("Admin", False, 4)]


class Command(BaseCommand):
    help = "Add the starter rate card, firm settings and project templates if they are missing."

    @transaction.atomic
    def handle(self, *args, **opts):
        FirmSettings.get()
        services = {}
        for name, billable, order in SERVICES:
            services[name], _ = Service.objects.get_or_create(name=name, defaults={"billable": billable, "order": order})
        made = 0
        for i, (name, desc, tasks, lines) in enumerate(TEMPLATES):
            if ProjectTemplate.objects.filter(name=name).exists():
                continue
            t = ProjectTemplate.objects.create(name=name, description=desc, revision_rounds=2, order=i)
            for n, (stage, title, days, owner, prio, repeat) in enumerate(tasks):
                TemplateTask.objects.create(template=t, stage=stage, title=title, offset_days=days, owner=owner,
                                            priority=prio, repeat=repeat, order=n)
            for n, (kind, svc, label, amount, est) in enumerate(lines):
                TemplateFeeLine.objects.create(template=t, kind=kind, service=services[svc], label=label,
                                               amount=amount, estimate_hours=est, order=n)
            made += 1
        ensure_profiles()
        self.stdout.write(f"Defaults ready ({made} template{'s' if made != 1 else ''} added).")
