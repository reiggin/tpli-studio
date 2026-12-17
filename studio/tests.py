from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import logic
from .models import (Contact, FeeKind, FeeLine, FirmSettings, Lead, Milestone, Note, PersonRate, Profile, Project,
                     ProjectTemplate, Service, Stage, Task, TimeEntry)

User = get_user_model()


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_defaults", stdout=open("/dev/null", "w"))
        cls.amy = User.objects.create_user("amy", "amy@example.com", "pw-long-enough-1", first_name="Amy")
        cls.amy.profile.role = Profile.Role.OWNER
        cls.amy.profile.save()
        cls.adm = User.objects.create_user("kim", "kim@example.com", "pw-long-enough-2", first_name="Kim")
        cls.adm.profile.role = Profile.Role.ADMIN
        cls.adm.profile.save()
        cls.des = User.objects.create_user("dee", "dee@example.com", "pw-long-enough-3", first_name="Dee")
        cls.design = Service.objects.get(name="Design")
        cls.design.default_rate = Decimal("150.00")
        cls.design.save()
        cls.oversight = Service.objects.get(name="Project oversight")
        cls.oversight.default_rate = Decimal("100.00")
        cls.oversight.save()
        cls.tpl = ProjectTemplate.objects.get(name="Design + project oversight")

    def setUp(self):
        cache.clear()

    def make_project(self, **kw):
        client = Contact.objects.create(name="Pat Client", kind=Contact.Kind.CLIENT)
        defaults = dict(name="Kitchen refresh", client=client, template=self.tpl, stage=Stage.CONSULT,
                        lead_designer=self.amy)
        defaults.update(kw)
        p = Project.objects.create(**defaults)
        p.team.add(self.amy)
        logic.apply_template(p, by=self.amy)
        return p


class TemplateAndStageTests(Base):
    def test_template_sets_fee_lines_and_first_stage_tasks(self):
        p = self.make_project()
        self.assertEqual(p.fee_lines.count(), 3)
        consult = p.fee_lines.get(kind=FeeKind.FIXED)
        self.assertEqual(consult.amount, Decimal("249.00"))
        self.assertEqual(p.tasks.filter(stage=Stage.CONSULT).count(), 2)
        self.assertEqual(p.tasks.exclude(stage=Stage.CONSULT).count(), 0)
        self.assertEqual(p.revision_rounds_allowed, 2)

    def test_admin_tasks_go_to_the_admin(self):
        p = self.make_project()
        t = p.tasks.get(title__startswith="Confirm the consult")
        self.assertEqual(t.owner, self.adm)
        self.assertEqual(p.tasks.get(title__startswith="Prepare").owner, self.amy)

    def test_moving_stage_adds_that_stages_tasks_once(self):
        p = self.make_project()
        logic.move_stage(p, Stage.PROPOSAL, by=self.amy)
        self.assertEqual(p.tasks.filter(stage=Stage.PROPOSAL).count(), 3)
        logic.move_stage(p, Stage.CONSULT, by=self.amy)
        logic.move_stage(p, Stage.PROPOSAL, by=self.amy)
        self.assertEqual(p.tasks.filter(stage=Stage.PROPOSAL).count(), 3)
        self.assertTrue(Note.objects.filter(project=p, kind=Note.Kind.STAGE).exists())
        self.assertEqual(p.stage_logs.filter(left_at__isnull=True).count(), 1)

    def test_review_counts_revision_rounds(self):
        p = self.make_project(stage=Stage.DESIGN)
        logic.move_stage(p, Stage.REVIEW)
        logic.move_stage(p, Stage.DESIGN)
        logic.move_stage(p, Stage.REVIEW)
        p.refresh_from_db()
        self.assertEqual(p.revision_rounds_used, 2)

    def test_stage_move_past_open_tasks_asks_first(self):
        p = self.make_project()
        self.client.force_login(self.amy)
        r = self.client.post(reverse("project_stage", args=[p.pk]), {"stage": Stage.DESIGN})
        self.assertContains(r, "These earlier tasks are still open")
        p.refresh_from_db()
        self.assertEqual(p.stage, Stage.CONSULT)
        self.client.post(reverse("project_stage", args=[p.pk]), {"stage": Stage.DESIGN, "confirm": "1"})
        p.refresh_from_db()
        self.assertEqual(p.stage, Stage.DESIGN)

    def test_ready_to_advance_when_stage_tasks_done(self):
        p = self.make_project()
        self.assertFalse(logic.ready_to_advance(p))
        for t in p.tasks.filter(stage=p.stage):
            logic.complete_task(t)
        self.assertTrue(logic.ready_to_advance(p))

    def test_weekly_site_check_repeats(self):
        p = self.make_project(stage=Stage.PROCUREMENT)
        logic.move_stage(p, Stage.IMPLEMENTATION)
        t = p.tasks.get(title="Weekly site check")
        self.assertEqual(t.repeat, "weekly")
        nxt = logic.complete_task(t)
        self.assertEqual(nxt.due_date, t.due_date + timedelta(days=7))
        self.assertEqual(nxt.repeat, "weekly")

    def test_seed_is_safe_to_rerun_and_keeps_edits(self):
        self.tpl.revision_rounds = 5
        self.tpl.save()
        call_command("seed_defaults", stdout=open("/dev/null", "w"))
        self.tpl.refresh_from_db()
        self.assertEqual(self.tpl.revision_rounds, 5)
        self.assertEqual(ProjectTemplate.objects.count(), 3)


class TimeTests(Base):
    def test_rounding_up(self):
        self.assertEqual(logic.round_minutes(1, 15), 15)
        self.assertEqual(logic.round_minutes(15, 15), 15)
        self.assertEqual(logic.round_minutes(16, 15), 30)
        self.assertEqual(logic.round_minutes(0, 15), 0)
        self.assertEqual(logic.round_minutes(7, 1), 7)

    def test_timer_snapshots_rate_and_rounds(self):
        p = self.make_project()
        entry, _ = logic.start_timer(self.amy, p)
        self.assertEqual(entry.fee_line.service, self.design)
        self.assertEqual(entry.rate, Decimal("150.00"))
        self.assertTrue(entry.billable)
        entry.started_at = timezone.now() - timedelta(minutes=52)
        entry.save()
        logic.stop_timer(entry)
        entry.refresh_from_db()
        self.assertEqual(entry.minutes, 60)
        self.assertFalse(entry.running)
        self.assertEqual(entry.amount, Decimal("150.00"))

    def test_one_timer_per_person(self):
        p1 = self.make_project()
        p2 = self.make_project(name="Primary suite")
        e1, _ = logic.start_timer(self.amy, p1)
        e2, stopped = logic.start_timer(self.amy, p2)
        self.assertEqual(stopped.pk, e1.pk)
        self.assertEqual(TimeEntry.objects.filter(user=self.amy, running=True).count(), 1)

    def test_person_rate_and_project_rate(self):
        p = self.make_project()
        line = p.fee_lines.get(service=self.design)
        PersonRate.objects.create(user=self.des, service=self.design, rate=Decimal("95.00"))
        self.assertEqual(line.rate_for(self.des), Decimal("95.00"))
        self.assertEqual(line.rate_for(self.amy), Decimal("150.00"))
        line.rate = Decimal("175.00")
        line.save()
        self.assertEqual(line.rate_for(self.des), Decimal("175.00"))

    def test_rate_change_does_not_rewrite_logged_time(self):
        p = self.make_project()
        self.client.force_login(self.amy)
        line = p.fee_lines.get(service=self.design)
        r = self.client.post(reverse("time_new"), {"project": p.pk, "fee_line": line.pk, "date": "2026-12-01",
                                                   "duration": "1:10", "note": "Space plan", "billable": "on"})
        self.assertEqual(r.status_code, 302)
        e = TimeEntry.objects.get()
        self.assertEqual(e.minutes, 75)
        self.design.default_rate = Decimal("200.00")
        self.design.save()
        e.refresh_from_db()
        self.assertEqual(e.rate, Decimal("150.00"))
        # Editing only the note keeps the old rate too.
        self.client.post(reverse("time_edit", args=[e.pk]), {"project": p.pk, "fee_line": line.pk, "date": "2026-12-01",
                                                            "duration": "1:15", "note": "Space plan v2", "billable": "on"})
        e.refresh_from_db()
        self.assertEqual(e.rate, Decimal("150.00"))
        self.assertEqual(e.note, "Space plan v2")

    def test_duration_formats(self):
        from .forms import TimeEntryForm
        p = self.make_project()
        for raw, mins in [("1:30", 90), ("1.5", 90), ("90m", 90), ("2h", 120)]:
            f = TimeEntryForm({"project": p.pk, "date": "2026-12-01", "duration": raw}, projects=Project.objects.all())
            self.assertTrue(f.is_valid(), f.errors)
            self.assertEqual(f.cleaned_data["duration"], mins)
        f = TimeEntryForm({"project": p.pk, "date": "2026-12-01", "duration": "lots"}, projects=Project.objects.all())
        self.assertFalse(f.is_valid())

    def test_budget_levels(self):
        p = self.make_project()
        line = p.fee_lines.get(service=self.design)
        line.kind = FeeKind.HOURLY_CAP
        line.estimate_hours = Decimal("10")
        line.save()
        TimeEntry.objects.create(user=self.amy, project=p, fee_line=line, minutes=8 * 60, rate=150)
        u = logic.line_usage(line)
        self.assertEqual(u["percent"], 80)
        self.assertEqual(u["level"], "amber")
        TimeEntry.objects.create(user=self.amy, project=p, fee_line=line, minutes=60, rate=150)
        self.assertEqual(logic.line_usage(line)["level"], "red")
        self.assertEqual(logic.project_health(p)[0], "red")

    def test_fixed_fee_effective_rate(self):
        p = self.make_project()
        consult = p.fee_lines.get(kind=FeeKind.FIXED)
        TimeEntry.objects.create(user=self.amy, project=p, fee_line=consult, minutes=120, rate=0, billable=False)
        self.assertEqual(logic.line_usage(consult)["effective_rate"], Decimal("124.50"))


class BillingTests(Base):
    def setUp(self):
        super().setUp()
        self.p = self.make_project()
        self.line = self.p.fee_lines.get(service=self.design)
        self.e1 = TimeEntry.objects.create(user=self.amy, project=self.p, fee_line=self.line, minutes=90, rate=150, note="A")
        self.e2 = TimeEntry.objects.create(user=self.amy, project=self.p, fee_line=self.line, minutes=30, rate=150, note="B")
        self.nb = TimeEntry.objects.create(user=self.adm, project=self.p, fee_line=self.line, minutes=30, rate=0, billable=False)

    def test_review_approve_and_mark_billed(self):
        self.client.force_login(self.amy)
        r = self.client.get(reverse("billing"))
        self.assertContains(r, "$300.00")
        self.client.post(reverse("billing_approve"), {"ids": [self.e1.pk, self.e2.pk]})
        self.e1.refresh_from_db()
        self.assertEqual(self.e1.status, "approved")
        r = self.client.post(reverse("billing_mark_billed"), {"ids": [self.e1.pk, self.e2.pk]})
        self.e1.refresh_from_db()
        self.assertEqual(self.e1.status, "approved")  # no invoice number, nothing happens
        self.client.post(reverse("billing_mark_billed"), {"ids": [self.e1.pk], "invoice_ref": "1042"})
        self.e1.refresh_from_db()
        self.assertEqual((self.e1.status, self.e1.invoice_ref), ("billed", "1042"))
        r = self.client.post(reverse("time_edit", args=[self.e1.pk]), {"project": self.p.pk, "date": "2026-12-01", "duration": "5:00"})
        self.e1.refresh_from_db()
        self.assertEqual(self.e1.minutes, 90)  # locked

    def test_summary_page(self):
        self.client.force_login(self.amy)
        r = self.client.get(reverse("billing_summary"), {"project": self.p.pk, "status": "unbilled"})
        self.assertContains(r, "Total: $300.00")

    def test_designer_cannot_see_billing_or_fees(self):
        self.p.team.add(self.des)
        self.client.force_login(self.des)
        self.assertEqual(self.client.get(reverse("billing")).status_code, 403)
        self.assertEqual(self.client.get(reverse("project_fees", args=[self.p.pk])).status_code, 403)
        r = self.client.get(reverse("project_time", args=[self.p.pk]))
        self.assertNotContains(r, "$150.00")


class AccessTests(Base):
    def test_designer_sees_only_their_projects(self):
        mine = self.make_project(name="Dee's den", lead_designer=self.des)
        other = self.make_project(name="Amy only")
        self.client.force_login(self.des)
        self.assertEqual(self.client.get(reverse("project_detail", args=[mine.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("project_detail", args=[other.pk])).status_code, 404)
        r = self.client.get(reverse("projects"))
        self.assertContains(r, "Dee&#x27;s den")
        self.assertNotContains(r, "Amy only")

    def test_login_required_and_public_pages(self):
        self.assertEqual(self.client.get(reverse("today")).status_code, 302)
        self.assertEqual(self.client.get(reverse("intake")).status_code, 200)

    def test_login_lockout(self):
        for _ in range(5):
            self.client.post(reverse("login"), {"username": "amy", "password": "wrong"})
        r = self.client.post(reverse("login"), {"username": "amy", "password": "pw-long-enough-1"})
        self.assertContains(r, "Too many failed tries")


class TodayTests(Base):
    def test_today_sections(self):
        p = self.make_project()
        today = timezone.localdate()
        Task.objects.create(project=p, title="Late one", owner=self.amy, due_date=today - timedelta(days=2))
        Task.objects.create(project=p, title="Due now", owner=self.amy, due_date=today)
        Task.objects.create(project=p, title="Tile approval", owner=self.amy, waiting_on="client", follow_up_date=today)
        stale = self.make_project(name="Quiet one")
        Project.objects.filter(pk=stale.pk).update(last_activity_at=timezone.now() - timedelta(days=10))
        Milestone.objects.create(project=p, name="Design presentation", date=today + timedelta(days=2))
        self.client.force_login(self.amy)
        r = self.client.get(reverse("today"))
        for text in ["Late one", "Due now", "Tile approval", "Quiet one", "Design presentation"]:
            self.assertContains(r, text)
        ctx = logic.today_for(self.amy, Project.objects.all())
        self.assertEqual([t.title for t in ctx["overdue"]][:1], ["Late one"])
        self.assertNotIn("Tile approval", [t.title for t in ctx["due_today"]])

    def test_task_toggle_with_htmx(self):
        p = self.make_project()
        t = p.tasks.first()
        self.client.force_login(self.amy)
        r = self.client.post(reverse("task_toggle", args=[t.pk]), HTTP_HX_REQUEST="true")
        self.assertContains(r, "trow done")
        t.refresh_from_db()
        self.assertTrue(t.is_done)

    def test_snooze_moves_follow_up_for_waiting_tasks(self):
        p = self.make_project()
        t = Task.objects.create(project=p, title="Quote", owner=self.amy, waiting_on="vendor",
                                follow_up_date=timezone.localdate())
        self.client.force_login(self.amy)
        self.client.post(reverse("task_snooze", args=[t.pk]), {"days": 3})
        t.refresh_from_db()
        self.assertEqual(t.follow_up_date, timezone.localdate() + timedelta(days=3))

    def test_all_pages_render(self):
        p = self.make_project()
        Milestone.objects.create(project=p, name="Install", date=timezone.localdate())
        logic.start_timer(self.amy, p)
        lead = Lead.objects.create(name="Jo Lead", email="jo@example.com")
        self.client.force_login(self.amy)
        urls = [reverse(n) for n in ["today", "projects", "project_new", "tasks", "task_new", "timesheet", "time_new",
                                    "billing", "leads", "lead_new", "contacts", "contact_new", "settings", "changelog"]]
        urls += [reverse(n, args=[p.pk]) for n in ["project_detail", "project_edit", "project_tasks", "project_schedule",
                                                    "project_time", "project_fees", "fee_line_new"]]
        urls += [reverse("projects") + "?view=list", reverse("lead_detail", args=[lead.pk]),
                 reverse("lead_convert", args=[lead.pk]), reverse("project_gantt_json", args=[p.pk]),
                 reverse("time_choices") + f"?project={p.pk}", "/admin/"]
        self.amy.is_staff = self.amy.is_superuser = True
        self.amy.save()
        for u in urls:
            self.assertEqual(self.client.get(u).status_code, 200, u)


class ProjectFormTests(Base):
    def test_create_project_with_new_client(self):
        self.client.force_login(self.amy)
        r = self.client.post(reverse("project_new"), {
            "name": "Guest bath", "template": self.tpl.pk, "stage": Stage.CONSULT, "priority": 2,
            "lead_designer": self.amy.pk, "new_client_name": "Sam New", "new_client_email": "sam@example.com"})
        self.assertEqual(r.status_code, 302)
        p = Project.objects.get(name="Guest bath")
        self.assertEqual(p.client.name, "Sam New")
        self.assertEqual(p.fee_lines.count(), 3)
        self.assertTrue(p.tasks.exists())

    def test_edit_stage_runs_stage_logic(self):
        p = self.make_project()
        self.client.force_login(self.amy)
        self.client.post(reverse("project_edit", args=[p.pk]), {
            "name": p.name, "client": p.client_id, "stage": Stage.PROPOSAL, "status": "active", "priority": 2,
            "lead_designer": self.amy.pk, "revision_rounds_allowed": 2, "revision_rounds_used": 0})
        p.refresh_from_db()
        self.assertEqual(p.stage, Stage.PROPOSAL)
        self.assertTrue(p.tasks.filter(stage=Stage.PROPOSAL).exists())

    def test_gantt_drag_saves(self):
        p = self.make_project()
        m = Milestone.objects.create(project=p, name="Install", date="2026-12-10")
        self.client.force_login(self.amy)
        r = self.client.post(reverse("gantt_move", args=[p.pk]),
                             data=f'{{"id": "milestone-{m.pk}", "start": "2026-12-15", "end": "2026-12-15"}}',
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)
        m.refresh_from_db()
        self.assertEqual(str(m.date), "2026-12-15")


class LeadTests(Base):
    def test_public_intake_creates_lead(self):
        r = self.client.post(reverse("intake"), {"name": "Jo Web", "email": "jo@example.com", "project_type": "Living room"})
        self.assertRedirects(r, reverse("intake_thanks"))
        lead = Lead.objects.get()
        self.assertEqual((lead.source, lead.status), ("website", "new"))

    def test_intake_honeypot(self):
        self.client.post(reverse("intake"), {"name": "Bot", "email": "b@example.com", "website": "spam"})
        self.assertFalse(Lead.objects.exists())

    def test_intake_rate_limit(self):
        for i in range(5):
            self.client.post(reverse("intake"), {"name": f"P{i}", "email": f"p{i}@example.com"})
        r = self.client.post(reverse("intake"), {"name": "P9", "email": "p9@example.com"})
        self.assertEqual(r.status_code, 429)

    def test_convert_lead(self):
        lead = Lead.objects.create(name="Jo Lead", email="jo@example.com", project_type="Kitchen")
        Note.objects.create(lead=lead, body="Called, booked consult")
        self.client.force_login(self.amy)
        r = self.client.post(reverse("lead_convert", args=[lead.pk]), {
            "project_name": "Lead kitchen", "template": self.tpl.pk, "lead_designer": self.amy.pk, "stage": Stage.CONSULT})
        lead.refresh_from_db()
        self.assertEqual(lead.status, "converted")
        p = lead.project
        self.assertRedirects(r, reverse("project_detail", args=[p.pk]))
        self.assertEqual(p.client.email, "jo@example.com")
        self.assertTrue(p.notes.filter(body="Called, booked consult").exists())
        self.assertEqual(p.fee_lines.count(), 3)


class CalendarFeedTests(Base):
    def test_feed(self):
        p = self.make_project()
        token = self.amy.profile.calendar_token
        r = self.client.get(reverse("calendar_feed", args=[token]))
        self.assertEqual(r.status_code, 200)
        self.assertIn("BEGIN:VCALENDAR", r.content.decode())
        self.assertIn("Prepare for the consult", r.content.decode())
        self.assertEqual(self.client.get(reverse("calendar_feed", args=["x" * 30])).status_code, 404)
        del p


class SettingsTests(Base):
    def test_firm_settings_singleton(self):
        self.assertEqual(FirmSettings.get().pk, FirmSettings.get().pk)
        self.assertEqual(FirmSettings.get().rounding_minutes, 15)

    def test_fee_line_validation(self):
        from .forms import FeeLineForm
        f = FeeLineForm({"kind": "hourly_cap", "service": self.design.pk, "label": "Capped"})
        self.assertFalse(f.is_valid())
        f = FeeLineForm({"kind": "fixed", "service": self.design.pk, "label": "Design fee"})
        self.assertFalse(f.is_valid())
        self.assertTrue(FeeLine)


class ImportTests(Base):
    CSV = (b"First Name,Last Name,E-mail Address,Mobile Phone,Company,Type,Birthday,City,State,Zip,Newsletter\n"
           b"Pat,Morgan,pat@example.com,704-555-0101,,Client,05/17/1980,Concord,NC,28025,yes\n"
           b"Gil,Builder,gil@example.com,704-555-0102,GL Construction,GC,March 3,,,,\n"
           b"Pat,Again,PAT@example.com,,,,,,,,\n"
           b",,,,,,,,,,\n"
           b"Bad,Date,bad@example.com,,,,someday,,,,\n")

    def upload(self, data=None):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.amy)
        return self.client.post(reverse("contacts_import"),
                                {"file": SimpleUploadedFile("list.csv", data or self.CSV, content_type="text/csv")})

    def test_guesses_and_import(self):
        r = self.upload()
        self.assertRedirects(r, reverse("contacts_import_map"))
        r = self.client.get(reverse("contacts_import_map"))
        cols = {c["header"]: c["guess"] for c in r.context["columns"]}
        self.assertEqual(cols["First Name"], "first_name")
        self.assertEqual(cols["E-mail Address"], "email")
        self.assertEqual(cols["Mobile Phone"], "phone")
        self.assertEqual(cols["Zip"], "zip")
        post = {f"col{c['i']}": c["guess"] for c in r.context["columns"]}
        post.update({"default_kind": "client", "duplicates": "skip"})
        r = self.client.post(reverse("contacts_import_map"), post)
        res = r.context["result"]
        self.assertEqual(res["created"], 3)
        pat = Contact.objects.get(email="pat@example.com")
        self.assertEqual(pat.name, "Pat Morgan")
        self.assertEqual(pat.address, "Concord, NC 28025")
        self.assertEqual(str(pat.birthday), "1980-05-17")
        self.assertTrue(pat.newsletter_opt_in)
        gil = Contact.objects.get(email="gil@example.com")
        self.assertEqual((gil.kind, gil.birthday.month, gil.birthday.year), ("contractor", 3, Contact.NO_YEAR))
        self.assertTrue(any("same email" in s for s in res["skipped"]))
        self.assertTrue(any("someday" in s for s in res["notes"]))
        self.assertNotIn("contact_import", self.client.session)

    def test_duplicates_fill_blank_fields(self):
        Contact.objects.create(name="Pat Morgan", email="pat@example.com")
        self.upload()
        r = self.client.get(reverse("contacts_import_map"))
        post = {f"col{c['i']}": c["guess"] for c in r.context["columns"]}
        post.update({"default_kind": "client", "duplicates": "fill"})
        r = self.client.post(reverse("contacts_import_map"), post)
        self.assertEqual(r.context["result"]["updated"], 1)
        self.assertEqual(Contact.objects.get(email="pat@example.com").phone, "704-555-0101")

    def test_mapping_rules(self):
        self.upload()
        r = self.client.post(reverse("contacts_import_map"), {"col0": "email", "col2": "email"})
        self.assertContains(r, "Each field can be picked once")
        r = self.client.post(reverse("contacts_import_map"), {"col3": "phone"})
        self.assertContains(r, "Pick at least one column for the name")
        self.assertFalse(Contact.objects.filter(email="gil@example.com").exists())

    def test_preview_does_not_import(self):
        self.upload()
        self.client.post(reverse("contacts_import_map"), {"col0": "first_name", "col1": "last_name", "preview": "1"})
        self.assertEqual(Contact.objects.count(), 0)

    def test_bad_files_and_designers(self):
        r = self.upload(b"just a header\n")
        self.assertContains(r, "at least one contact")
        self.client.force_login(self.des)
        self.assertEqual(self.client.get(reverse("contacts_import")).status_code, 403)

    def test_birthday_formats(self):
        from .importer import parse_birthday
        self.assertEqual(str(parse_birthday("1980-05-17")), "1980-05-17")
        self.assertEqual(str(parse_birthday("5/17/80")), "1980-05-17")
        self.assertEqual(parse_birthday("5/17").year, Contact.NO_YEAR)
        self.assertEqual(str(parse_birthday("May 17, 1980")), "1980-05-17")
        self.assertEqual(str(parse_birthday("17-May")), "1904-05-17")
        self.assertIsNone(parse_birthday("13/45/2000"))


class CalendarTests(Base):
    def test_federal_holidays_2026(self):
        from datetime import date
        from .calendar_data import federal_holidays
        h = federal_holidays(2026)
        self.assertEqual(h[date(2026, 1, 19)], "Martin Luther King Jr. Day")
        self.assertEqual(h[date(2026, 5, 25)], "Memorial Day")
        self.assertEqual(h[date(2026, 11, 26)], "Thanksgiving Day")
        self.assertEqual(h[date(2026, 7, 3)], "Independence Day (observed)")  # July 4, 2026 is a Saturday
        self.assertEqual(h[date(2026, 9, 7)], "Labor Day")

    def test_observed_new_year_falls_in_december(self):
        from datetime import date
        from .calendar_data import holidays_between
        h = holidays_between(date(2027, 12, 1), date(2027, 12, 31))
        self.assertEqual(h[date(2027, 12, 31)], "New Year's Day (observed)")  # Jan 1, 2028 is a Saturday

    def test_month_and_day_views(self):
        from datetime import date
        p = self.make_project()
        Milestone.objects.create(project=p, name="Install day", date=date(2026, 12, 15))
        Contact.objects.create(name="Pat Bday", birthday=date(1904, 12, 15))
        self.client.force_login(self.amy)
        r = self.client.get(reverse("calendar_mini") + "?month=2026-12")
        self.assertContains(r, "December 2026")
        self.assertContains(r, "Install day")
        self.assertContains(r, "Christmas Day")
        r = self.client.get(reverse("calendar_day", args=["2026-12-15"]))
        self.assertContains(r, "Install day")
        self.assertContains(r, "Pat Bday&#x27;s birthday")
        self.assertEqual(self.client.get(reverse("calendar_day", args=["nope"])).status_code, 404)

    def test_designer_sees_only_own_project_dates(self):
        from datetime import date
        other = self.make_project(name="Not Dee's")
        Milestone.objects.create(project=other, name="Secret milestone", date=date(2026, 12, 15))
        self.client.force_login(self.des)
        r = self.client.get(reverse("calendar_day", args=["2026-12-15"]))
        self.assertNotContains(r, "Secret milestone")

    def test_sidebar_has_calendar_and_user_menu(self):
        self.client.force_login(self.amy)
        r = self.client.get(reverse("today"))
        self.assertContains(r, 'id="minical"')
        self.assertContains(r, 'id="usermenu"')
        self.assertContains(r, "Sign out")
        self.assertContains(r, "favicon.svg")


class PhoneParityTests(Base):
    def test_phase_and_milestone_edit_without_drag(self):
        p = self.make_project()
        from .models import Phase
        ph = Phase.objects.create(project=p, name="Design", start="2026-12-01", end="2026-12-20")
        m = Milestone.objects.create(project=p, name="Install", date="2026-12-10")
        self.client.force_login(self.amy)
        self.assertContains(self.client.get(reverse("project_schedule", args=[p.pk])), reverse("phase_edit", args=[p.pk, ph.pk]))
        self.client.post(reverse("phase_edit", args=[p.pk, ph.pk]), {"name": "Design", "start": "2026-12-02", "end": "2026-12-28"})
        ph.refresh_from_db()
        self.assertEqual(str(ph.end), "2026-12-28")
        self.client.post(reverse("milestone_edit", args=[p.pk, m.pk]), {"name": "Install day", "date": "2026-12-12"})
        m.refresh_from_db()
        self.assertEqual((m.name, str(m.date)), ("Install day", "2026-12-12"))

    def test_project_page_has_stage_picker(self):
        p = self.make_project()
        self.client.force_login(self.amy)
        r = self.client.get(reverse("project_detail", args=[p.pk]))
        self.assertContains(r, 'id="stage-pick"')


class ThemeTests(Base):
    def test_dark_mode_saves_to_profile_and_renders(self):
        self.client.force_login(self.amy)
        r = self.client.get("/")
        self.assertContains(r, 'data-theme="light"')
        self.assertContains(r, 'class="um-theme"')
        r = self.client.post("/theme/", {"theme": "dark", "next": "/tasks/"})
        self.assertRedirects(r, "/tasks/", fetch_redirect_response=False)
        self.amy.profile.refresh_from_db()
        self.assertEqual(self.amy.profile.theme, "dark")
        self.assertEqual(r.cookies["theme"].value, "dark")
        r = self.client.get("/")
        self.assertContains(r, 'data-theme="dark"')
        self.assertContains(r, 'aria-checked="true"')
        r = self.client.post("/theme/", {"theme": "light"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(r.status_code, 204)

    def test_next_cannot_leave_the_site(self):
        self.client.force_login(self.amy)
        r = self.client.post("/theme/", {"theme": "dark", "next": "//evil.example.com/"})
        self.assertEqual(r["Location"], "/")

    def test_login_page_uses_cookie(self):
        self.client.cookies["theme"] = "dark"
        self.assertContains(self.client.get("/login/"), 'data-theme="dark"')


class IconTests(TestCase):
    def test_root_icon_addresses_point_at_static_files(self):
        for path, target in (("/favicon.ico", "studio/favicon.ico"), ("/apple-touch-icon.png", "studio/apple-touch-icon.png")):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 302)
            self.assertIn(target, r["Location"])


class CapitalizationTests(TestCase):
    def test_names_and_addresses(self):
        from studio.textcase import fix_address, fix_name
        self.assertEqual(fix_name("ROBERT MCDONALD JR"), "Robert McDonald Jr")
        self.assertEqual(fix_name("mary o'brien"), "Mary O'Brien")
        self.assertEqual(fix_name("Kim DeLuca"), "Kim DeLuca")  # mixed case is left alone
        self.assertEqual(fix_address("PO BOX 44, KANNAPOLIS, NC 28081"), "PO Box 44, Kannapolis, NC 28081")
        self.assertEqual(fix_address("1200 w 1st st nw apt 2b, salisbury, nc"), "1200 W 1st St NW Apt 2B, Salisbury, NC")
        self.assertEqual(fix_address("55 OAK CT"), "55 Oak Ct")

    def test_command_previews_then_applies(self):
        from io import StringIO
        from django.core.management import call_command
        from studio.models import Contact
        c = Contact.objects.create(name="JANE DOE", address="12 ELM ST, CONCORD, NC 28025")
        keep = Contact.objects.create(name="Kim DeLuca", address="")
        call_command("fix_capitalization", stdout=StringIO())
        c.refresh_from_db()
        self.assertEqual(c.name, "JANE DOE")
        call_command("fix_capitalization", "--apply", stdout=StringIO())
        c.refresh_from_db(); keep.refresh_from_db()
        self.assertEqual((c.name, c.address), ("Jane Doe", "12 Elm St, Concord, NC 28025"))
        self.assertEqual(keep.name, "Kim DeLuca")


from django.core import mail
from django.test import override_settings


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", EMAIL_CONFIGURED=True,
                   EMAIL_RATE_PER_MINUTE=6000, STUDIO_BASE_URL="https://tplistudio.com")
class EmailTests(Base):
    def setUp(self):
        super().setUp()
        from .models import Campaign, Suppression
        self.Campaign, self.Suppression = Campaign, Suppression
        f = FirmSettings.get()
        f.mailing_address = "123 Main St, Concord, NC 28025"
        f.save()
        self.c1 = Contact.objects.create(name="Pat Morgan", email="pat@example.com", newsletter_opt_in=True)
        self.c2 = Contact.objects.create(name="Pat Dup", email="PAT@example.com", newsletter_opt_in=True)
        self.c3 = Contact.objects.create(name="Gil Limon", email="gil@example.com", kind="contractor")
        self.c4 = Contact.objects.create(name="Gone Away", email="gone@example.com", newsletter_opt_in=True)
        Suppression.objects.create(email="Gone@Example.com")
        self.client.force_login(self.amy)

    def new(self, layout="newsletter"):
        self.client.post(reverse("campaign_new"), {"layout": layout})
        return self.Campaign.objects.latest("pk")

    def test_audience_dedupes_and_leaves_out_unsubscribed(self):
        from . import emailing
        c = self.new()
        self.assertEqual([p.email.lower() for p in emailing.audience(c)], ["pat@example.com"])
        c.subscribers_only = False
        self.assertEqual(len(emailing.audience(c)), 2)
        c.kinds = "contractor"
        self.assertEqual([p.name for p in emailing.audience(c)], ["Gil Limon"])

    def test_designers_cannot_open_email(self):
        self.client.force_login(self.des)
        self.assertEqual(self.client.get(reverse("email_home")).status_code, 403)

    def test_edit_sections_and_picture(self):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        c = self.new()
        buf = io.BytesIO(); Image.new("RGB", (2400, 1200), "#e9ae9c").save(buf, "JPEG")
        data = {"name": "Spring", "subject": "Spring news", "preheader": "", "headline": "Hello {first_name}",
                "intro": "Hi **there**", "button_label": "", "button_url": "", "signoff": "Amy",
                "subscribers_only": "on", "s0-title": "Kitchen", "s0-body": "Done.", "s0-button_label": "See it",
                "s0-button_url": "example.com/k", "s1-title": "", "s1-body": "",
                "hero_upload": SimpleUploadedFile("big.jpg", buf.getvalue(), content_type="image/jpeg")}
        r = self.client.post(reverse("campaign_edit", args=[c.pk]), data)
        self.assertEqual(r.status_code, 302)
        c.refresh_from_db()
        self.assertEqual(len(c.sections), 1)
        self.assertEqual(c.sections[0]["button_url"], "https://example.com/k")
        self.assertEqual(c.hero_image.width, 1200)
        img = self.client.get(f"/e/img/{c.hero_image.token}.jpg")
        self.assertEqual(img["Content-Type"], "image/jpeg")
        pv = self.client.get(reverse("campaign_preview", args=[c.pk])).content.decode()
        self.assertIn("Hello Amy", pv)
        self.assertIn("<strong>there</strong>", pv)
        self.assertIn("123 Main St, Concord", pv)

    def test_send_unsubscribe_and_opens(self):
        from . import emailing
        c = self.new()
        r = self.client.post(reverse("campaign_send", args=[c.pk]), {"when": "now", "confirm": "1"})
        self.assertEqual(r.status_code, 302)
        c.refresh_from_db()
        self.assertEqual(c.status, "sending")
        self.assertEqual(emailing.send_batch(sleep=lambda s: None), 1)
        c.refresh_from_db()
        self.assertEqual(c.status, "sent")
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, ["pat@example.com"])
        rec = c.recipients.get()
        self.assertIn(f"/e/u/{rec.token}/", m.extra_headers["List-Unsubscribe"])
        self.assertIn("Hi Pat", m.alternatives[0][0])
        # opening the page alone does not unsubscribe (link scanners); the button does
        self.client.logout()
        self.client.get(f"/e/u/{rec.token}/")
        self.assertFalse(self.Suppression.has("pat@example.com"))
        self.client.post(f"/e/u/{rec.token}/", {"List-Unsubscribe": "One-Click"})
        self.assertTrue(self.Suppression.has("pat@example.com"))
        self.c1.refresh_from_db()
        self.assertFalse(self.c1.newsletter_opt_in)
        self.client.get(f"/e/o/{rec.token}.gif")
        rec.refresh_from_db()
        self.assertIsNotNone(rec.opened_at)

    def test_send_needs_mailing_address_and_confirmation(self):
        c = self.new()
        self.client.post(reverse("campaign_send", args=[c.pk]), {"when": "now"})
        c.refresh_from_db()
        self.assertEqual(c.status, "draft")
        FirmSettings.objects.update(mailing_address="")
        self.client.post(reverse("campaign_send", args=[c.pk]), {"when": "now", "confirm": "1"})
        c.refresh_from_db()
        self.assertEqual(c.status, "draft")

    def test_scheduled_campaign_starts_on_time(self):
        from . import emailing
        c = self.new()
        later = timezone.localtime() + timedelta(hours=2)
        self.client.post(reverse("campaign_send", args=[c.pk]),
                         {"when": "later", "send_at": later.strftime("%Y-%m-%dT%H:%M"), "confirm": "1"})
        c.refresh_from_db()
        self.assertEqual(c.status, "scheduled")
        self.assertEqual(emailing.promote_scheduled(), 0)
        self.assertEqual(emailing.promote_scheduled(timezone.now() + timedelta(hours=3)), 1)
        c.refresh_from_db()
        self.assertEqual(c.status, "sending")

    def test_test_send(self):
        c = self.new("announcement")
        self.client.post(reverse("campaign_test", args=[c.pk]), {"to": "me@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(mail.outbox[0].subject.startswith("[Test]"))

    def test_import_does_not_resubscribe(self):
        from .importer import run_import
        run_import(["Name", "Email", "Newsletter"], [["Gone Away", "gone@example.com", "yes"],
                                                     ["New Person", "new@example.com", "yes"]],
                   {0: "name", 1: "email", 2: "newsletter"}, "client", "skip")
        self.assertTrue(Contact.objects.get(email="new@example.com").newsletter_opt_in)

    def test_pages_render(self):
        c = self.new()
        for url in [reverse("email_home"), reverse("campaign_edit", args=[c.pk]), reverse("campaign_detail", args=[c.pk])]:
            self.assertEqual(self.client.get(url).status_code, 200, url)


class ContactBulkTests(Base):
    def setUp(self):
        super().setUp()
        from .models import Suppression
        self.a = Contact.objects.create(name="A One", email="a@example.com")
        self.b = Contact.objects.create(name="B Two", email="b@example.com")
        self.c = Contact.objects.create(name="C Three", email="")
        self.gone = Contact.objects.create(name="Gone", email="gone@example.com")
        Suppression.objects.create(email="gone@example.com")
        self.client.force_login(self.amy)

    def test_sign_up_picked_skips_unsubscribed_and_blank(self):
        r = self.client.post("/contacts/bulk/", {"ids": [self.a.pk, self.c.pk, self.gone.pk], "action": "newsletter_on",
                                                 "back": "/contacts/?q=x"})
        self.assertEqual(r["Location"], "/contacts/?q=x")
        self.assertEqual(set(Contact.objects.filter(newsletter_opt_in=True).values_list("name", flat=True)), {"A One"})

    def test_all_matching_and_type_change(self):
        self.client.post("/contacts/bulk/", {"scope": "all", "q": "o", "action": "kind:vendor"})
        self.assertEqual(set(Contact.objects.filter(kind="vendor").values_list("name", flat=True)),
                         {"A One", "B Two", "Gone"})

    def test_delete_keeps_project_clients_and_needs_admin(self):
        self.make_project(client=self.a)
        self.client.post("/contacts/bulk/", {"ids": [self.a.pk, self.b.pk], "action": "delete"})
        self.assertTrue(Contact.objects.filter(pk=self.a.pk).exists())
        self.assertFalse(Contact.objects.filter(pk=self.b.pk).exists())
        self.client.force_login(self.des)
        self.assertEqual(self.client.post("/contacts/bulk/", {"ids": [self.c.pk], "action": "delete"}).status_code, 403)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", EMAIL_CONFIGURED=True,
                   EMAIL_RATE_PER_MINUTE=6000, STUDIO_BASE_URL="https://tplistudio.com",
                   EMAIL_UNSUBSCRIBE="postmark", POSTMARK_SERVER_TOKEN="tok", POSTMARK_STREAM="newsletter")
class PostmarkUnsubscribeTests(Base):
    def setUp(self):
        super().setUp()
        FirmSettings.objects.update_or_create(pk=1, defaults={"mailing_address": "PO Box 1, Concord, NC"})
        self.pat = Contact.objects.create(name="Pat Morgan", email="pat@example.com", newsletter_opt_in=True)
        self.client.force_login(self.amy)

    def test_uses_postmark_link_and_copies_its_unsubscribes(self):
        from . import emailing
        from .models import Campaign, Suppression
        self.client.post(reverse("campaign_new"), {"layout": "newsletter"})
        c = Campaign.objects.latest("pk")
        self.client.post(reverse("campaign_send", args=[c.pk]), {"when": "now", "confirm": "1"})
        emailing.send_batch(sleep=lambda s: None)
        m = mail.outbox[0]
        self.assertIn('href="{{{ pm:unsubscribe }}}"', m.alternatives[0][0])
        self.assertIn("{{{ pm:unsubscribe }}}", m.body)
        self.assertNotIn("List-Unsubscribe", m.extra_headers)
        # preview never shows the placeholder
        self.assertNotIn("pm:unsubscribe", self.client.get(reverse("campaign_preview", args=[c.pk])).content.decode())
        dump = {"Suppressions": [
            {"EmailAddress": "Pat@Example.com", "SuppressionReason": "ManualSuppression", "Origin": "Recipient",
             "CreatedAt": "2026-12-17T08:58:33-05:00"},
            {"EmailAddress": "bad@example.com", "SuppressionReason": "HardBounce", "Origin": "Recipient",
             "CreatedAt": "2026-12-17T09:00:00-05:00"}]}
        self.assertEqual(emailing.sync_postmark_suppressions(fetch=lambda: dump), 2)
        self.assertEqual(emailing.sync_postmark_suppressions(fetch=lambda: dump), 0)
        self.assertEqual(Suppression.objects.get(email="bad@example.com").reason, "bounced")
        self.pat.refresh_from_db()
        self.assertFalse(self.pat.newsletter_opt_in)
        self.assertEqual(emailing.stats(c)["unsubscribed"], 1)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", EMAIL_CONFIGURED=True,
                   STUDIO_BASE_URL="https://tplistudio.com")
class WebCopyTests(Base):
    def test_test_email_view_in_browser_link_works(self):
        import re
        from .models import Campaign
        FirmSettings.objects.update_or_create(pk=1, defaults={"mailing_address": "PO Box 1"})
        self.client.force_login(self.amy)
        self.client.post(reverse("campaign_new"), {"layout": "announcement"})
        c = Campaign.objects.latest("pk")
        self.client.post(reverse("campaign_test", args=[c.pk]), {"to": "me@example.com"})
        html = mail.outbox[0].alternatives[0][0]
        url = re.search(r'href="https://tplistudio.com(/e/w/[^"]+)"', html).group(1)
        self.client.logout()
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Hi there", r.content.decode())
        self.assertEqual(self.client.get("/e/w/forged-token/").status_code, 404)
