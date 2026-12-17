"""TPLI Studio data model.

The project is the center. Tasks, milestones, phases, fee lines, time entries and notes all hang off it.
Contacts (clients, contractors, vendors) link to projects. Leads become projects at the in-person consult.
"""
import secrets
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

User = settings.AUTH_USER_MODEL


class Stage(models.IntegerChoices):
    LEAD = 1, "Lead intake"
    PHONE = 2, "Phone consult"
    CONSULT = 3, "In-person consult"
    PROPOSAL = 4, "Proposal and fee schedule"
    AGREEMENT = 5, "Client agreement"
    DESIGN = 6, "Design"
    REVIEW = 7, "Design review"
    FINAL_DESIGN = 8, "Design finalization"
    PROCUREMENT = 9, "Product procurement"
    IMPLEMENTATION = 10, "Implementation"
    FINALIZATION = 11, "Finalization"


# Stages grouped the way the portfolio board shows them.
PHASES = [
    ("Win the client", [1, 2, 3, 4, 5]),
    ("Design", [6, 7, 8]),
    ("Deliver", [9, 10]),
    ("Close out", [11]),
]


def phase_name(stage):
    for name, stages in PHASES:
        if stage in stages:
            return name
    return ""


class Priority(models.IntegerChoices):
    HIGH = 1, "High"
    NORMAL = 2, "Normal"
    LOW = 3, "Low"


def new_token():
    return secrets.token_urlsafe(24)


class FirmSettings(models.Model):
    """One row. Firm-wide rules."""
    rounding_minutes = models.PositiveSmallIntegerField(
        default=15, help_text="Time entries round UP to this many minutes. 1 means no rounding.")
    stall_days = models.PositiveSmallIntegerField(
        default=7, help_text="An active project with no activity for this many days shows as stalled.")
    timer_alert_hours = models.DecimalField(
        max_digits=4, decimal_places=1, default=Decimal("3.0"),
        help_text="Warn when a timer has run this many hours.")
    budget_warn_percent = models.PositiveSmallIntegerField(default=75)
    budget_alert_percent = models.PositiveSmallIntegerField(default=90)
    email_from_name = models.CharField(
        max_length=120, default="The Plumb Line Interiors", help_text="The sender name people see in their inbox.")
    email_from_address = models.EmailField(
        blank=True, help_text="Sends from this address. Leave blank to use DEFAULT_FROM_EMAIL from the server settings.")
    email_reply_to = models.EmailField(blank=True, help_text="Replies go here. Leave blank to use the from address.")
    mailing_address = models.CharField(
        max_length=255, blank=True,
        help_text="Required by law (CAN-SPAM) at the bottom of every newsletter. A street address or a PO box.")

    class Meta:
        verbose_name = verbose_name_plural = "Firm settings"

    def __str__(self):
        return "Firm settings"

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Profile(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        ADMIN = "admin", "Admin"
        DESIGNER = "designer", "Designer"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.DESIGNER)
    initials = models.CharField(max_length=4, blank=True)
    calendar_token = models.CharField(max_length=64, default=new_token, unique=True)
    theme = models.CharField(max_length=10, choices=[("light", "Light"), ("dark", "Dark")], default="light")

    def __str__(self):
        return f"{self.user} ({self.get_role_display()})"

    @property
    def sees_everything(self):
        return self.role in (self.Role.OWNER, self.Role.ADMIN)

    @property
    def sees_money(self):
        return self.role in (self.Role.OWNER, self.Role.ADMIN)


class Service(models.Model):
    """A kind of work with a default hourly rate: design, project oversight, admin."""
    name = models.CharField(max_length=80, unique=True)
    default_rate = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    billable = models.BooleanField(default=True, help_text="New time on this service is billable by default.")
    active = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class PersonRate(models.Model):
    """A person's own rate for a service, when it differs from the default."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="rates")
    service = models.ForeignKey(Service, on_delete=models.CASCADE)
    rate = models.DecimalField(max_digits=8, decimal_places=2)

    class Meta:
        unique_together = [("user", "service")]


class Contact(models.Model):
    class Kind(models.TextChoices):
        CLIENT = "client", "Client"
        CONTRACTOR = "contractor", "Contractor"
        VENDOR = "vendor", "Vendor"
        TRADE = "trade", "Trade"
        OTHER = "other", "Other"

    name = models.CharField(max_length=160)
    company = models.CharField(max_length=160, blank=True)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.CLIENT)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.CharField(max_length=255, blank=True)
    birthday = models.DateField(null=True, blank=True,
                                help_text="Year optional. A birthday saved without a year is stored as 1904.")
    notes = models.TextField(blank=True)
    newsletter_opt_in = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    NO_YEAR = 1904  # a leap year, so Feb 29 birthdays fit

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.company})" if self.company else self.name

    @property
    def birthday_display(self):
        if not self.birthday:
            return ""
        if self.birthday.year == self.NO_YEAR:
            return self.birthday.strftime("%B %-d")
        return self.birthday.strftime("%m/%d/%Y")


class ProjectTemplate(models.Model):
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    revision_rounds = models.PositiveSmallIntegerField(default=2, help_text="Design revision rounds included.")
    active = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name


class TemplateTask(models.Model):
    class Owner(models.TextChoices):
        LEAD = "lead", "Lead designer"
        ADMIN = "admin", "Admin"

    template = models.ForeignKey(ProjectTemplate, on_delete=models.CASCADE, related_name="tasks")
    stage = models.PositiveSmallIntegerField(choices=Stage.choices)
    title = models.CharField(max_length=200)
    offset_days = models.PositiveSmallIntegerField(default=3, help_text="Due this many days after the stage starts.")
    priority = models.PositiveSmallIntegerField(choices=Priority.choices, default=Priority.NORMAL)
    owner = models.CharField(max_length=6, choices=Owner.choices, default=Owner.LEAD)
    repeat = models.CharField(max_length=10, blank=True, default="",
                              choices=[("", "Does not repeat"), ("weekly", "Every week"),
                                       ("biweekly", "Every 2 weeks"), ("monthly", "Every month")])
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["stage", "order", "id"]

    def __str__(self):
        return self.title


class FeeKind(models.TextChoices):
    FIXED = "fixed", "Fixed fee"
    INSTALLMENT = "installment", "Fixed fee in installments"
    HOURLY = "hourly", "Hourly"
    HOURLY_CAP = "hourly_cap", "Hourly with a cap"


class TemplateFeeLine(models.Model):
    template = models.ForeignKey(ProjectTemplate, on_delete=models.CASCADE, related_name="fee_lines")
    kind = models.CharField(max_length=12, choices=FeeKind.choices)
    service = models.ForeignKey(Service, on_delete=models.PROTECT)
    label = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    estimate_hours = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]


class Lead(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "New"
        PHONE_BOOKED = "phone_booked", "Phone consult booked"
        PHONE_DONE = "phone_done", "Phone consult done"
        CONVERTED = "converted", "Became a project"
        CLOSED = "closed", "Not a fit / closed"

    class Source(models.TextChoices):
        WEBSITE = "website", "Website form"
        REFERRAL = "referral", "Referral"
        HOUZZ = "houzz", "Houzz"
        INSTAGRAM = "instagram", "Instagram"
        TPLR = "tplr", "The Plumb Line Realty"
        OTHER = "other", "Other"

    name = models.CharField(max_length=160)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.CharField(max_length=255, blank=True)
    source = models.CharField(max_length=12, choices=Source.choices, default=Source.WEBSITE)
    project_type = models.CharField(max_length=160, blank=True, help_text="Rooms or scope, in their words.")
    budget_range = models.CharField(max_length=80, blank=True)
    timeline = models.CharField(max_length=80, blank=True)
    message = models.TextField(blank=True)
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.NEW)
    follow_up_date = models.DateField(null=True, blank=True)
    owner = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="leads")
    project = models.OneToOneField("Project", on_delete=models.SET_NULL, null=True, blank=True, related_name="lead")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name

    @property
    def is_open(self):
        return self.status in (self.Status.NEW, self.Status.PHONE_BOOKED, self.Status.PHONE_DONE)


class Project(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ON_HOLD = "on_hold", "On hold"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    name = models.CharField(max_length=160)
    client = models.ForeignKey(Contact, on_delete=models.PROTECT, null=True, blank=True, related_name="client_projects")
    contacts = models.ManyToManyField(Contact, blank=True, related_name="projects",
                                      help_text="Contractors, vendors and others on this project.")
    address = models.CharField(max_length=255, blank=True)
    template = models.ForeignKey(ProjectTemplate, on_delete=models.SET_NULL, null=True, blank=True)
    stage = models.PositiveSmallIntegerField(choices=Stage.choices, default=Stage.CONSULT)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    priority = models.PositiveSmallIntegerField(choices=Priority.choices, default=Priority.NORMAL)
    lead_designer = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="led_projects")
    team = models.ManyToManyField(User, blank=True, related_name="team_projects")
    start_date = models.DateField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    revision_rounds_allowed = models.PositiveSmallIntegerField(default=2)
    revision_rounds_used = models.PositiveSmallIntegerField(default=0)
    files_link = models.URLField(blank=True, help_text="Link to the project's Drive or Dropbox folder.")
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_activity_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["priority", "name"]

    def __str__(self):
        return self.name

    @property
    def phase(self):
        return phase_name(self.stage)

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE

    def touch(self):
        Project.objects.filter(pk=self.pk).update(last_activity_at=timezone.now())


class StageLog(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="stage_logs")
    stage = models.PositiveSmallIntegerField(choices=Stage.choices)
    entered_at = models.DateTimeField(default=timezone.now)
    left_at = models.DateTimeField(null=True, blank=True)
    by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ["entered_at"]


class Task(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        DONE = "done", "Done"

    class WaitingOn(models.TextChoices):
        NONE = "", "Nobody"
        CLIENT = "client", "Client"
        CONTRACTOR = "contractor", "Contractor"
        VENDOR = "vendor", "Vendor"
        OTHER = "other", "Someone else"

    class Repeat(models.TextChoices):
        NONE = "", "Does not repeat"
        WEEKLY = "weekly", "Every week"
        BIWEEKLY = "biweekly", "Every 2 weeks"
        MONTHLY = "monthly", "Every month"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks", null=True, blank=True)
    stage = models.PositiveSmallIntegerField(choices=Stage.choices, null=True, blank=True)
    title = models.CharField(max_length=200)
    notes = models.TextField(blank=True)
    owner = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="tasks")
    due_date = models.DateField(null=True, blank=True)
    priority = models.PositiveSmallIntegerField(choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=5, choices=Status.choices, default=Status.OPEN)
    waiting_on = models.CharField(max_length=12, choices=WaitingOn.choices, blank=True, default="")
    follow_up_date = models.DateField(null=True, blank=True, help_text="When to check back, if waiting on someone.")
    repeat = models.CharField(max_length=10, choices=Repeat.choices, blank=True, default="")
    completed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    from_template = models.ForeignKey(TemplateTask, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ["status", "due_date", "priority", "id"]

    def __str__(self):
        return self.title

    @property
    def is_done(self):
        return self.status == self.Status.DONE

    def overdue(self, today=None):
        today = today or timezone.localdate()
        return not self.is_done and self.due_date is not None and self.due_date < today

    def next_due(self):
        base = self.due_date or timezone.localdate()
        if self.repeat == self.Repeat.WEEKLY:
            return base + timedelta(days=7)
        if self.repeat == self.Repeat.BIWEEKLY:
            return base + timedelta(days=14)
        if self.repeat == self.Repeat.MONTHLY:
            month = base.month % 12 + 1
            year = base.year + (1 if base.month == 12 else 0)
            day = min(base.day, 28)
            return base.replace(year=year, month=month, day=day)
        return None


class ChecklistItem(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="checklist")
    text = models.CharField(max_length=200)
    done = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]


class Phase(models.Model):
    """A bar on the project's Gantt chart."""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="phases")
    name = models.CharField(max_length=120)
    start = models.DateField()
    end = models.DateField()
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["start", "order", "id"]

    def __str__(self):
        return self.name


class Milestone(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="milestones")
    name = models.CharField(max_length=120)
    date = models.DateField()
    done = models.BooleanField(default=False)

    class Meta:
        ordering = ["date", "id"]

    def __str__(self):
        return self.name


def money(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class FeeLine(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="fee_lines")
    kind = models.CharField(max_length=12, choices=FeeKind.choices)
    service = models.ForeignKey(Service, on_delete=models.PROTECT)
    label = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                 help_text="Fixed fee total.")
    rate = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True,
                               help_text="Hourly rate for this project. Leave blank to use the rate card.")
    estimate_hours = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True,
                                         help_text="Hours sold or estimated. For a capped line, the cap.")
    paid = models.BooleanField(default=False, help_text="Fixed fee paid in full.")
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.label

    @property
    def is_hourly(self):
        return self.kind in (FeeKind.HOURLY, FeeKind.HOURLY_CAP)

    @property
    def is_capped(self):
        return self.kind == FeeKind.HOURLY_CAP

    def rate_for(self, user):
        if self.rate is not None:
            return self.rate
        pr = PersonRate.objects.filter(user=user, service=self.service).first()
        return pr.rate if pr else self.service.default_rate

    def default_billable(self):
        return self.is_hourly and self.service.billable


class Installment(models.Model):
    fee_line = models.ForeignKey(FeeLine, on_delete=models.CASCADE, related_name="installments")
    label = models.CharField(max_length=120, help_text="For example: at signing.")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    due_date = models.DateField(null=True, blank=True)
    invoiced = models.BooleanField(default=False)

    class Meta:
        ordering = ["due_date", "id"]


class TimeEntry(models.Model):
    class Status(models.TextChoices):
        UNBILLED = "unbilled", "Unbilled"
        APPROVED = "approved", "Approved"
        BILLED = "billed", "Billed"

    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="time_entries")
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="time_entries")
    fee_line = models.ForeignKey(FeeLine, on_delete=models.PROTECT, null=True, blank=True, related_name="time_entries")
    task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name="time_entries")
    stage = models.PositiveSmallIntegerField(choices=Stage.choices, null=True, blank=True)
    date = models.DateField(default=timezone.localdate)
    minutes = models.PositiveIntegerField(default=0)
    note = models.CharField(max_length=500, blank=True, help_text="The client may see this on the invoice.")
    billable = models.BooleanField(default=True)
    rate = models.DecimalField(max_digits=8, decimal_places=2, default=0,
                               help_text="Copied from the rate card when saved, so later rate changes never alter it.")
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.UNBILLED)
    invoice_ref = models.CharField(max_length=60, blank=True, help_text="QuickBooks invoice number.")
    running = models.BooleanField(default=False)
    started_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        verbose_name_plural = "time entries"

    def __str__(self):
        return f"{self.user} {self.date} {self.minutes} min"

    @property
    def hours(self):
        return Decimal(self.minutes) / Decimal(60)

    @property
    def amount(self):
        if not self.billable:
            return Decimal("0.00")
        return money(self.hours * self.rate)

    @property
    def locked(self):
        return self.status == self.Status.BILLED

    def elapsed_minutes(self, now=None):
        if not self.running or not self.started_at:
            return self.minutes
        now = now or timezone.now()
        return self.minutes + int((now - self.started_at).total_seconds() // 60)


class Note(models.Model):
    class Kind(models.TextChoices):
        NOTE = "note", "Note"
        CALL = "call", "Call"
        MEETING = "meeting", "Meeting"
        SITE = "site", "Site visit"
        STAGE = "stage", "Stage change"
        SYSTEM = "system", "System"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="notes", null=True, blank=True)
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="activity", null=True, blank=True)
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.NOTE)
    body = models.TextField()
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]


# ---------- email and newsletters ----------

def short_token():
    return secrets.token_urlsafe(16)


class EmailImage(models.Model):
    """A picture for an email. Kept in the database so the nightly backup includes it."""
    token = models.CharField(max_length=40, unique=True, default=short_token)
    name = models.CharField(max_length=200, blank=True)
    content_type = models.CharField(max_length=40, default="image/jpeg")
    data = models.BinaryField()
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name or self.token

    @property
    def ext(self):
        return "png" if self.content_type == "image/png" else "jpg"


class Campaign(models.Model):
    class Layout(models.TextChoices):
        NEWSLETTER = "newsletter", "Newsletter"
        ANNOUNCEMENT = "announcement", "Announcement"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SCHEDULED = "scheduled", "Scheduled"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        CANCELED = "canceled", "Canceled"

    name = models.CharField(max_length=160, help_text="Only your team sees this, e.g. Spring 2027 newsletter.")
    layout = models.CharField(max_length=20, choices=Layout.choices, default=Layout.NEWSLETTER)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    subject = models.CharField(max_length=200, blank=True)
    preheader = models.CharField(max_length=200, blank=True,
                                 help_text="The short preview line most inboxes show after the subject.")
    headline = models.CharField(max_length=200, blank=True)
    hero_image = models.ForeignKey(EmailImage, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    intro = models.TextField(blank=True)
    button_label = models.CharField(max_length=60, blank=True)
    button_url = models.URLField(blank=True)
    sections = models.JSONField(default=list, blank=True)
    signoff = models.TextField(blank=True, default="Warmly,\nAmy and The Plumb Line Interiors team")
    # audience
    subscribers_only = models.BooleanField(
        default=True, help_text="Only contacts marked as signed up for the newsletter.")
    kinds = models.CharField(max_length=120, blank=True, help_text="Contact types, comma-separated. Blank means all.")
    # sending
    send_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name

    @property
    def kind_list(self):
        return [k for k in self.kinds.split(",") if k]

    @property
    def editable(self):
        return self.status in (self.Status.DRAFT, self.Status.SCHEDULED)


class CampaignRecipient(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Waiting"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="recipients")
    contact = models.ForeignKey(Contact, null=True, blank=True, on_delete=models.SET_NULL, related_name="emails")
    email = models.EmailField()
    name = models.CharField(max_length=160, blank=True)
    token = models.CharField(max_length=40, unique=True, default=short_token)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    error = models.CharField(max_length=255, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    opened_at = models.DateTimeField(null=True, blank=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["email"]
        constraints = [models.UniqueConstraint(fields=["campaign", "email"], name="one_send_per_address")]

    def __str__(self):
        return f"{self.email} ({self.get_status_display()})"


class Suppression(models.Model):
    """Addresses that never get newsletters, whatever their contact record says."""
    class Reason(models.TextChoices):
        UNSUBSCRIBED = "unsubscribed", "Unsubscribed"
        BOUNCED = "bounced", "Bounced"
        MANUAL = "manual", "Added by the team"

    email = models.EmailField(unique=True)
    reason = models.CharField(max_length=14, choices=Reason.choices, default=Reason.UNSUBSCRIBED)
    campaign = models.ForeignKey(Campaign, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    @classmethod
    def has(cls, email):
        return bool(email) and cls.objects.filter(email=email.strip().lower()).exists()
