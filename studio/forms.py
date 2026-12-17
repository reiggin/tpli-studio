from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from .models import (Campaign, Contact, FeeLine, Installment, Lead, Milestone, Note, Phase, Project, ProjectTemplate, Stage,
                     Task, TimeEntry)


def active_users():
    return get_user_model().objects.filter(is_active=True).order_by("first_name", "username")


class UserChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.get_full_name() or obj.username


class UserMultipleField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return obj.get_full_name() or obj.username


class StyledMixin:
    """Gives every widget the app's input class."""

    def _style(self):
        for f in self.fields.values():
            w = f.widget
            if isinstance(w, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
                w.attrs.setdefault("class", "check")
            else:
                w.attrs.setdefault("class", "input")


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kw):
        super().__init__(format="%Y-%m-%d", **kw)


class ProjectForm(StyledMixin, forms.ModelForm):
    lead_designer = UserChoiceField(queryset=active_users(), required=False)
    team = UserMultipleField(queryset=active_users(), required=False, widget=forms.CheckboxSelectMultiple,
                             help_text="Everyone who works on it. They see the project and can log time.")
    new_client_name = forms.CharField(required=False, label="Or a new client's name",
                                      help_text="Leave blank if you picked a client above.")
    new_client_email = forms.EmailField(required=False, label="New client's email")
    new_client_phone = forms.CharField(required=False, label="New client's phone")

    class Meta:
        model = Project
        fields = ["name", "client", "address", "template", "stage", "status", "priority", "lead_designer", "team",
                  "start_date", "target_date", "revision_rounds_allowed", "revision_rounds_used", "files_link",
                  "description"]
        widgets = {"start_date": DateInput(), "target_date": DateInput(),
                   "description": forms.Textarea(attrs={"rows": 3})}
        help_texts = {"template": "Sets the fee lines and the tasks created at each stage."}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["client"].queryset = Contact.objects.filter(kind=Contact.Kind.CLIENT)
        self.fields["client"].required = False
        self.fields["template"].queryset = ProjectTemplate.objects.filter(active=True)
        self.fields["lead_designer"].queryset = active_users()
        self.fields["team"].queryset = active_users()
        if self.instance.pk:
            for f in ("new_client_name", "new_client_email", "new_client_phone", "template"):
                self.fields.pop(f)
        else:
            for f in ("status", "revision_rounds_allowed", "revision_rounds_used"):
                self.fields.pop(f)
        self._style()

    def clean(self):
        data = super().clean()
        if not self.instance.pk and data.get("client") and data.get("new_client_name"):
            raise ValidationError("Pick an existing client or type a new one, not both.")
        return data

    def save(self, commit=True):
        project = super().save(commit=False)
        name = self.cleaned_data.get("new_client_name")
        if name and not project.client_id:
            project.client = Contact.objects.create(
                name=name, email=self.cleaned_data.get("new_client_email", ""),
                phone=self.cleaned_data.get("new_client_phone", ""), kind=Contact.Kind.CLIENT)
        if commit:
            project.save()
            self.save_m2m()
        return project


class TaskForm(StyledMixin, forms.ModelForm):
    owner = UserChoiceField(queryset=active_users(), required=False)

    class Meta:
        model = Task
        fields = ["title", "project", "stage", "owner", "due_date", "priority", "waiting_on", "follow_up_date",
                  "repeat", "notes"]
        widgets = {"due_date": DateInput(), "follow_up_date": DateInput(), "notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *a, projects=None, **kw):
        super().__init__(*a, **kw)
        if projects is not None:
            self.fields["project"].queryset = projects.filter(status__in=[Project.Status.ACTIVE, Project.Status.ON_HOLD])
        self.fields["project"].required = False
        self.fields["owner"].queryset = active_users()
        self._style()

    def clean(self):
        data = super().clean()
        if data.get("waiting_on") and not data.get("follow_up_date"):
            self.add_error("follow_up_date", "Pick a date to check back.")
        if data.get("project") and not data.get("stage"):
            data["stage"] = data["project"].stage
        return data


class QuickTaskForm(forms.Form):
    title = forms.CharField(max_length=200, widget=forms.TextInput(attrs={"class": "input", "placeholder": "Add a task"}))
    due_date = forms.DateField(required=False, widget=DateInput(attrs={"class": "input"}))


class NoteForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Note
        fields = ["kind", "body"]
        widgets = {"body": forms.Textarea(attrs={"rows": 2, "placeholder": "Add a note, call or meeting summary"})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["kind"].choices = [c for c in Note.Kind.choices if c[0] not in ("stage", "system")]
        self._style()


class MilestoneForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Milestone
        fields = ["name", "date"]
        widgets = {"date": DateInput(), "name": forms.TextInput(attrs={"placeholder": "Final presentation"})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._style()


class PhaseForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Phase
        fields = ["name", "start", "end"]
        widgets = {"start": DateInput(), "end": DateInput(), "name": forms.TextInput(attrs={"placeholder": "Design"})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._style()

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["end"] < data["start"]:
            raise ValidationError("The end date is before the start date.")
        return data


class FeeLineForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = FeeLine
        fields = ["kind", "service", "label", "amount", "rate", "estimate_hours", "paid"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._style()

    def clean(self):
        data = super().clean()
        kind = data.get("kind")
        if kind in ("fixed", "installment") and not data.get("amount"):
            self.add_error("amount", "A fixed fee needs an amount.")
        if kind == "hourly_cap" and not data.get("estimate_hours"):
            self.add_error("estimate_hours", "A capped line needs the cap in hours.")
        return data


class InstallmentForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Installment
        fields = ["label", "amount", "due_date", "invoiced"]
        widgets = {"due_date": DateInput(), "label": forms.TextInput(attrs={"placeholder": "At signing"}),
                   "amount": forms.NumberInput(attrs={"placeholder": "Amount"})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._style()


class TimeEntryForm(StyledMixin, forms.ModelForm):
    duration = forms.CharField(label="Time spent", help_text="1:30, 1.5 or 90m", max_length=12)
    user = UserChoiceField(queryset=active_users(), label="Person")

    class Meta:
        model = TimeEntry
        fields = ["user", "project", "fee_line", "task", "date", "note", "billable"]
        widgets = {"date": DateInput()}

    def __init__(self, *a, projects=None, can_pick_user=False, **kw):
        super().__init__(*a, **kw)
        if projects is not None:
            self.fields["project"].queryset = projects
        self.fields["user"].queryset = active_users()
        if not can_pick_user:
            self.fields.pop("user")
        else:
            self.fields["user"].required = False
            self.fields["user"].help_text = "Leave as is to log your own time."
        project = None
        pid = self.data.get("project") or self.initial.get("project") or getattr(self.instance, "project_id", None)
        if pid:
            project = Project.objects.filter(pk=getattr(pid, "pk", pid)).first()
        self.fields["fee_line"].queryset = FeeLine.objects.filter(project=project) if project else FeeLine.objects.none()
        self.fields["fee_line"].label = "Fee line"
        self.fields["task"].queryset = Task.objects.filter(project=project) if project else Task.objects.none()
        self.fields["task"].required = False
        if self.instance.pk and not self.is_bound:
            self.initial["duration"] = f"{self.instance.minutes // 60}:{self.instance.minutes % 60:02d}"
        self._style()

    def clean_duration(self):
        raw = self.cleaned_data["duration"].strip().lower().replace(" ", "")
        try:
            if ":" in raw:
                h, m = raw.split(":", 1)
                minutes = int(h or 0) * 60 + int(m or 0)
            elif raw.endswith("m"):
                minutes = int(raw[:-1])
            elif raw.endswith("h"):
                minutes = round(float(raw[:-1]) * 60)
            else:
                minutes = round(float(raw) * 60)
        except ValueError:
            raise ValidationError("Type the time like 1:30, 1.5 or 90m.")
        if minutes <= 0 or minutes > 24 * 60:
            raise ValidationError("Enter between 1 minute and 24 hours.")
        return minutes

    def clean(self):
        data = super().clean()
        line, project = data.get("fee_line"), data.get("project")
        if line and project and line.project_id != project.pk:
            self.add_error("fee_line", "That fee line belongs to another project.")
        return data


class LeadForm(StyledMixin, forms.ModelForm):
    owner = UserChoiceField(queryset=active_users(), required=False)

    class Meta:
        model = Lead
        fields = ["name", "email", "phone", "address", "source", "project_type", "budget_range", "timeline",
                  "message", "status", "follow_up_date", "owner", "notes"]
        widgets = {"follow_up_date": DateInput(), "message": forms.Textarea(attrs={"rows": 3}),
                   "notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["status"].choices = [c for c in Lead.Status.choices if c[0] != Lead.Status.CONVERTED]
        self.fields["owner"].queryset = active_users()
        self._style()


class IntakeForm(StyledMixin, forms.ModelForm):
    """The public form on the TPLI website. Keep it short."""
    website = forms.CharField(required=False, label="Leave this empty",
                              widget=forms.TextInput(attrs={"autocomplete": "off", "tabindex": "-1"}))

    class Meta:
        model = Lead
        fields = ["name", "email", "phone", "address", "project_type", "budget_range", "timeline", "message"]
        labels = {"name": "Your name", "address": "Project address", "project_type": "What rooms or project?",
                  "budget_range": "Budget range (optional)", "timeline": "When would you like to start?",
                  "message": "Tell us about your project"}
        widgets = {"message": forms.Textarea(attrs={"rows": 4})}
        help_texts = {"project_type": ""}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["email"].required = True
        self._style()

    def clean(self):
        data = super().clean()
        if data.get("website"):
            raise ValidationError("Something went wrong. Please call us instead.")
        return data


class ConvertLeadForm(StyledMixin, forms.Form):
    project_name = forms.CharField(max_length=160)
    template = forms.ModelChoiceField(queryset=ProjectTemplate.objects.none())
    lead_designer = UserChoiceField(queryset=active_users())
    stage = forms.TypedChoiceField(choices=Stage.choices, coerce=int, initial=Stage.CONSULT)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["template"].queryset = ProjectTemplate.objects.filter(active=True)
        self.fields["lead_designer"].queryset = active_users()
        self._style()


class ContactForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Contact
        fields = ["name", "company", "kind", "email", "phone", "address", "birthday", "newsletter_opt_in", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3}), "birthday": DateInput()}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._style()


class CampaignForm(StyledMixin, forms.ModelForm):
    kinds_pick = forms.MultipleChoiceField(
        choices=Contact.Kind.choices, required=False, widget=forms.CheckboxSelectMultiple, label="Contact types",
        help_text="Leave all unchecked to include every type.")
    hero_upload = forms.ImageField(required=False, label="Main picture",
                                   help_text="Optional. Wide photos look best. We shrink it to email size.")
    hero_remove = forms.BooleanField(required=False, label="Remove the main picture")

    class Meta:
        model = Campaign
        fields = ["name", "subject", "preheader", "headline", "intro", "button_label", "button_url", "signoff",
                  "subscribers_only"]
        labels = {"intro": "Message", "button_label": "Button words", "button_url": "Button link",
                  "subscribers_only": "Only people signed up for the newsletter", "preheader": "Preview line"}
        widgets = {"intro": forms.Textarea(attrs={"rows": 7}), "signoff": forms.Textarea(attrs={"rows": 2}),
                   "button_url": forms.URLInput(attrs={"placeholder": "https://"})}
        help_texts = {"intro": "Blank lines start a new paragraph. **bold**, *italic*, [words](https://link) and "
                               "{first_name} all work.",
                      "button_label": "Optional, e.g. See the project. Needs a link too."}

    def __init__(self, *a, **kw):
        kw.setdefault("label_suffix", "")
        super().__init__(*a, **kw)
        self.fields["subject"].required = True
        if self.instance and self.instance.pk:
            self.fields["kinds_pick"].initial = self.instance.kind_list
        self._style()

    def clean(self):
        data = super().clean()
        if bool(data.get("button_label")) != bool(data.get("button_url")):
            raise ValidationError("A button needs both its words and its link, or neither.")
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.kinds = ",".join(self.cleaned_data.get("kinds_pick") or [])
        if commit:
            obj.save()
        return obj
