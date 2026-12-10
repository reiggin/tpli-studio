from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from .models import (Contact, FeeLine, FirmSettings, Installment, Lead, Milestone, Note, Phase, PersonRate, Profile,
                     Project, ProjectTemplate, Service, StageLog, Task, TemplateFeeLine, TemplateTask, TimeEntry)

User = get_user_model()


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    fields = ["role", "initials"]
    verbose_name_plural = "Role in TPLI Studio"


class PersonRateInline(admin.TabularInline):
    model = PersonRate
    extra = 0
    verbose_name_plural = "This person's own rates (only where they differ from the rate card)"


admin.site.unregister(User)


@admin.register(User)
class StudioUserAdmin(UserAdmin):
    inlines = [ProfileInline, PersonRateInline]
    list_display = ["username", "first_name", "last_name", "email", "role", "is_active"]

    @admin.display(description="Role")
    def role(self, obj):
        p = getattr(obj, "profile", None)
        return p.get_role_display() if p else ""


@admin.register(FirmSettings)
class FirmSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not FirmSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ["name", "default_rate", "billable", "active", "order"]
    list_editable = ["default_rate", "billable", "active", "order"]


class TemplateTaskInline(admin.TabularInline):
    model = TemplateTask
    extra = 1
    fields = ["stage", "title", "offset_days", "owner", "priority", "repeat", "order"]


class TemplateFeeLineInline(admin.TabularInline):
    model = TemplateFeeLine
    extra = 0
    fields = ["kind", "service", "label", "amount", "estimate_hours", "order"]


@admin.register(ProjectTemplate)
class ProjectTemplateAdmin(admin.ModelAdmin):
    list_display = ["name", "revision_rounds", "active", "order"]
    inlines = [TemplateFeeLineInline, TemplateTaskInline]


class FeeLineInline(admin.TabularInline):
    model = FeeLine
    extra = 0


class MilestoneInline(admin.TabularInline):
    model = Milestone
    extra = 0


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["name", "client", "stage", "status", "priority", "lead_designer"]
    list_filter = ["status", "stage"]
    search_fields = ["name", "client__name", "address"]
    inlines = [FeeLineInline, MilestoneInline]


@admin.register(TimeEntry)
class TimeEntryAdmin(admin.ModelAdmin):
    """The one place billed (locked) time can be corrected."""
    list_display = ["date", "user", "project", "fee_line", "minutes", "billable", "rate", "status", "invoice_ref"]
    list_filter = ["status", "billable", "user"]
    search_fields = ["project__name", "note", "invoice_ref"]
    date_hierarchy = "date"


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ["title", "project", "stage", "owner", "due_date", "status"]
    list_filter = ["status", "owner"]
    search_fields = ["title", "project__name"]


admin.site.register(Contact, search_fields=["name", "company", "email"], list_display=["name", "company", "kind", "email", "phone"])
admin.site.register(Lead, list_display=["name", "source", "status", "created_at"], list_filter=["status", "source"])
admin.site.register(Note, list_display=["created_at", "project", "kind", "author"])
admin.site.register(Phase)
admin.site.register(Installment)
admin.site.register(StageLog, list_display=["project", "stage", "entered_at", "left_at"])
