from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .throttle import ThrottledLoginView

urlpatterns = [
    path("login/", ThrottledLoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", views.today, name="today"),

    path("projects/", views.projects, name="projects"),
    path("projects/new/", views.project_new, name="project_new"),
    path("projects/<int:pk>/", views.project_detail, name="project_detail"),
    path("projects/<int:pk>/edit/", views.project_edit, name="project_edit"),
    path("projects/<int:pk>/tasks/", views.project_tasks, name="project_tasks"),
    path("projects/<int:pk>/schedule/", views.project_schedule, name="project_schedule"),
    path("projects/<int:pk>/schedule.json", views.project_gantt_json, name="project_gantt_json"),
    path("projects/<int:pk>/schedule/move/", views.gantt_move, name="gantt_move"),
    path("projects/<int:pk>/phases/add/", views.phase_add, name="phase_add"),
    path("projects/<int:pk>/phases/<int:phase_id>/delete/", views.phase_delete, name="phase_delete"),
    path("projects/<int:pk>/milestones/add/", views.milestone_add, name="milestone_add"),
    path("projects/<int:pk>/milestones/<int:milestone_id>/toggle/", views.milestone_toggle, name="milestone_toggle"),
    path("projects/<int:pk>/milestones/<int:milestone_id>/delete/", views.milestone_delete, name="milestone_delete"),
    path("projects/<int:pk>/stage/", views.project_stage, name="project_stage"),
    path("projects/<int:pk>/note/", views.project_note, name="project_note"),
    path("projects/<int:pk>/time/", views.project_time, name="project_time"),
    path("projects/<int:pk>/fees/", views.project_fees, name="project_fees"),
    path("projects/<int:pk>/fees/new/", views.fee_line_edit, name="fee_line_new"),
    path("projects/<int:pk>/fees/<int:line_id>/", views.fee_line_edit, name="fee_line_edit"),
    path("projects/<int:pk>/fees/<int:line_id>/installments/", views.installment_add, name="installment_add"),
    path("projects/<int:pk>/installments/<int:inst_id>/toggle/", views.installment_toggle, name="installment_toggle"),
    path("projects/<int:pk>/contacts/add/", views.project_contact_add, name="project_contact_add"),
    path("projects/<int:pk>/contacts/<int:contact_id>/remove/", views.project_contact_remove, name="project_contact_remove"),

    path("tasks/", views.tasks, name="tasks"),
    path("tasks/new/", views.task_edit, name="task_new"),
    path("tasks/quick/", views.task_quick_add, name="task_quick_add"),
    path("tasks/<int:pk>/", views.task_edit, name="task_edit"),
    path("tasks/<int:pk>/toggle/", views.task_toggle, name="task_toggle"),
    path("tasks/<int:pk>/snooze/", views.task_snooze, name="task_snooze"),
    path("tasks/<int:pk>/delete/", views.task_delete, name="task_delete"),

    path("timer/start/", views.timer_start, name="timer_start"),
    path("timer/stop/", views.timer_stop, name="timer_stop"),
    path("time/", views.timesheet, name="timesheet"),
    path("time/new/", views.time_edit, name="time_new"),
    path("time/choices/", views.time_fee_lines, name="time_choices"),
    path("time/<int:pk>/", views.time_edit, name="time_edit"),
    path("time/<int:pk>/delete/", views.time_delete, name="time_delete"),

    path("billing/", views.billing, name="billing"),
    path("billing/approve/", views.billing_approve, name="billing_approve"),
    path("billing/unapprove/", views.billing_unapprove, name="billing_unapprove"),
    path("billing/billed/", views.billing_mark_billed, name="billing_mark_billed"),
    path("billing/summary/", views.billing_summary, name="billing_summary"),

    path("leads/", views.leads, name="leads"),
    path("leads/new/", views.lead_edit, name="lead_new"),
    path("leads/<int:pk>/", views.lead_detail, name="lead_detail"),
    path("leads/<int:pk>/edit/", views.lead_edit, name="lead_edit"),
    path("leads/<int:pk>/convert/", views.lead_convert, name="lead_convert"),
    path("intake/", views.intake, name="intake"),
    path("intake/thanks/", views.intake_thanks, name="intake_thanks"),

    path("contacts/", views.contacts, name="contacts"),
    path("contacts/new/", views.contact_edit, name="contact_new"),
    path("contacts/<int:pk>/", views.contact_detail, name="contact_detail"),
    path("contacts/<int:pk>/edit/", views.contact_edit, name="contact_edit"),

    path("cal/<str:token>.ics", views.calendar_feed, name="calendar_feed"),
    path("settings/", views.settings_page, name="settings"),
    path("changelog/", views.changelog, name="changelog"),
]
