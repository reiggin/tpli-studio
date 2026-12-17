"""Email: newsletters and announcements to contacts, plus the public unsubscribe and image pages."""
import base64
from datetime import datetime

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.staticfiles import finders
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import cache_control, never_cache
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import emailing
from .access import sees_everything
from .forms import CampaignForm
from .models import Campaign, CampaignRecipient, Contact, EmailImage, Suppression

STARTERS = {
    Campaign.Layout.NEWSLETTER: {
        "name": "Newsletter", "subject": "News from The Plumb Line Interiors",
        "preheader": "A finished project, a design tip and what's coming up at the studio.",
        "headline": "Hello from the studio",
        "intro": "Hi {first_name},\n\nA quick note with what we've been working on, one idea you can use at home, "
                 "and what's ahead for the season.",
        "sections": [
            {"title": "Project spotlight", "body": "Tell the story of a recent project: what the client wanted, the "
             "problem you solved and the detail you love most.", "button_label": "", "button_url": ""},
            {"title": "Design tip", "body": "One practical idea readers can try this weekend.",
             "button_label": "", "button_url": ""},
            {"title": "At the studio", "body": "New services, booking dates, events or a favorite find.",
             "button_label": "Start your project", "button_url": "https://tplistudio.com/intake/"},
        ],
    },
    Campaign.Layout.ANNOUNCEMENT: {
        "name": "Announcement", "subject": "An update from The Plumb Line Interiors",
        "preheader": "", "headline": "Something new at The Plumb Line Interiors",
        "intro": "Hi {first_name},\n\nShare the news in a few short paragraphs: what's happening, when, "
                 "and why it matters to them.",
        "button_label": "", "button_url": "", "sections": [],
    },
}


def staff_only(request):
    if not sees_everything(request.user):
        raise PermissionDenied


def campaign_or_404(request, pk):
    staff_only(request)
    return get_object_or_404(Campaign, pk=pk)


@login_required
def email_home(request):
    staff_only(request)
    campaigns = Campaign.objects.annotate(
        n_sent=Count("recipients", filter=Q(recipients__status=CampaignRecipient.Status.SENT)),
        n_open=Count("recipients", filter=Q(recipients__opened_at__isnull=False)))
    with_email = Contact.objects.exclude(email="")
    return render(request, "studio/email/home.html", {
        "campaigns": campaigns, "problems": emailing.ready_problems(),
        "subscribers": with_email.filter(newsletter_opt_in=True).count(),
        "with_email": with_email.count(), "suppressed": Suppression.objects.count(),
        "recent_unsubs": Suppression.objects.select_related("campaign")[:8],
        "postmark_unsubs": emailing.postmark_unsubscribes(),
        "postmark_sync": emailing.postmark_unsubscribes() and bool(settings.POSTMARK_SERVER_TOKEN),
    })


@login_required
@require_POST
def campaign_new(request):
    staff_only(request)
    layout = request.POST.get("layout")
    if layout not in Campaign.Layout.values:
        layout = Campaign.Layout.NEWSLETTER
    s = STARTERS[layout]
    when = timezone.localdate().strftime("%B %Y")
    c = Campaign.objects.create(
        layout=layout, name=f"{s['name']}, {when}", subject=s["subject"], preheader=s["preheader"],
        headline=s["headline"], intro=s["intro"], sections=[dict(x) for x in s["sections"]],
        button_label=s["button_label"] if "button_label" in s else "", button_url=s.get("button_url", ""),
        subscribers_only=(layout == Campaign.Layout.NEWSLETTER), created_by=request.user)
    return redirect("campaign_edit", pk=c.pk)


def _sections_from_post(request, campaign):
    """Read the section slots from the form. Returns (sections, errors)."""
    old = {i: s for i, s in enumerate(campaign.sections or [])}
    out, errors = [], []
    for i in range(emailing.MAX_SECTIONS):
        p = f"s{i}-"
        s = {k: request.POST.get(p + k, "").strip() for k in ("title", "body", "button_label", "button_url")}
        s["image"] = old.get(i, {}).get("image", "")
        if request.POST.get(p + "image_remove"):
            s["image"] = ""
        up = request.FILES.get(p + "image")
        if up:
            try:
                s["image"] = emailing.save_image(up, request.user, max_width=1008).token
            except ValueError as e:
                errors.append(f"Section {i + 1}: {e}")
        if s["button_url"] and not s["button_url"].startswith(("http://", "https://", "mailto:")):
            s["button_url"] = "https://" + s["button_url"]
        if bool(s["button_label"]) != bool(s["button_url"]):
            errors.append(f"Section {i + 1}: a link needs both its words and its address, or neither.")
        if request.POST.get(p + "delete"):
            continue
        if any(s.get(k) for k in ("title", "body", "image", "button_label")):
            out.append(s)
    return out, errors


@login_required
def campaign_edit(request, pk):
    c = campaign_or_404(request, pk)
    if not c.editable:
        messages.info(request, "This one has already gone out, so it can't be changed. Duplicate it to reuse it.")
        return redirect("campaign_detail", pk=c.pk)
    form = CampaignForm(request.POST or None, request.FILES or None, instance=c)
    if request.method == "POST":
        sections, sec_errors = _sections_from_post(request, c) if c.layout == Campaign.Layout.NEWSLETTER else (
            [], [])
        if form.is_valid() and not sec_errors:
            obj = form.save(commit=False)
            obj.sections = sections
            if form.cleaned_data.get("hero_remove"):
                obj.hero_image = None
            if form.cleaned_data.get("hero_upload"):
                try:
                    obj.hero_image = emailing.save_image(form.cleaned_data["hero_upload"], request.user)
                except ValueError as e:
                    form.add_error("hero_upload", str(e))
            if not form.errors:
                obj.save()
                messages.success(request, "Saved.")
                return redirect("campaign_detail" if "done" in request.POST else "campaign_edit", pk=c.pk)
        for e in sec_errors:
            messages.error(request, e)
    slots = list(c.sections or [])
    if c.layout == Campaign.Layout.NEWSLETTER:
        if request.method == "POST":
            slots = [{k: request.POST.get(f"s{i}-{k}", "") for k in ("title", "body", "button_label", "button_url")}
                     | {"image": (c.sections[i].get("image") if i < len(c.sections or []) else "")}
                     for i in range(emailing.MAX_SECTIONS)]
        shown = max(len([s for s in slots if any(s.values())]), 1)
        slots = [dict(x) for x in slots] + [{} for _ in range(emailing.MAX_SECTIONS)]
        slots = slots[:emailing.MAX_SECTIONS]
        for i, s in enumerate(slots):
            s["i"] = i
            s["hidden"] = i >= shown and not any(v for k, v in s.items() if k not in ("i",))
            s["image_url"] = f"/e/img/{s['image']}" if s.get("image") else ""
    return render(request, "studio/email/edit.html", {"c": c, "form": form, "slots": slots,
                                                       "max_sections": emailing.MAX_SECTIONS})


@login_required
def campaign_detail(request, pk):
    c = campaign_or_404(request, pk)
    ctx = {"c": c, "problems": emailing.ready_problems()}
    if c.editable:
        ctx["aud"] = emailing.audience_summary(c)
        ctx["kind_labels"] = [label for value, label in Contact.Kind.choices if value in c.kind_list]
    else:
        ctx["stats"] = emailing.stats(c)
        show = request.GET.get("show", "")
        rs = c.recipients.all()
        if show == "opened":
            rs = rs.exclude(opened_at=None)
        elif show in CampaignRecipient.Status.values:
            rs = rs.filter(status=show)
        elif show == "unsubscribed":
            rs = rs.exclude(unsubscribed_at=None)
        ctx.update(recipients=rs[:500], show=show)
    return render(request, "studio/email/detail.html", ctx)


@login_required
@xframe_options_sameorigin
def campaign_preview(request, pk):
    c = campaign_or_404(request, pk)
    name = request.user.get_full_name() or request.user.username
    _, html_body, text = emailing.render(c, None, preview_name=name)
    if request.GET.get("text"):
        return HttpResponse(text, content_type="text/plain; charset=utf-8")
    # In the preview, relative image paths work even before the public /e/ address is set up.
    html_body = html_body.replace(emailing.base_url() + "/e/", "/e/")
    return HttpResponse(html_body)


@login_required
@require_POST
def campaign_test(request, pk):
    c = campaign_or_404(request, pk)
    to = request.POST.get("to", "").strip() or request.user.email
    if not to or "@" not in to:
        messages.error(request, "Add an email address for the test.")
        return redirect("campaign_detail", pk=c.pk)
    if not settings.EMAIL_CONFIGURED:
        messages.error(request, "The server can't send email yet. See the setup notes on the Email page.")
        return redirect("campaign_detail", pk=c.pk)
    try:
        emailing.send_test(c, to, name=request.user.get_full_name())
    except Exception as e:
        messages.error(request, f"The test didn't send: {e}")
    else:
        messages.success(request, f"Test sent to {to}. Check the inbox (and the spam folder) in a minute.")
    return redirect("campaign_detail", pk=c.pk)


@login_required
@require_POST
def campaign_send(request, pk):
    c = campaign_or_404(request, pk)
    if not c.editable:
        return redirect("campaign_detail", pk=c.pk)
    problems = emailing.ready_problems()
    if problems:
        for p in problems:
            messages.error(request, p)
        return redirect("campaign_detail", pk=c.pk)
    if not c.subject.strip():
        messages.error(request, "Add a subject line first.")
        return redirect("campaign_edit", pk=c.pk)
    count = len(emailing.audience(c))
    if count == 0:
        messages.error(request, "Nobody matches this audience yet. Change who gets it, or mark contacts as "
                                "signed up for the newsletter.")
        return redirect("campaign_detail", pk=c.pk)
    if request.POST.get("confirm") != str(count):
        messages.error(request, "Tick the box to confirm before sending.")
        return redirect("campaign_detail", pk=c.pk)
    when = request.POST.get("when", "now")
    if when == "later":
        raw = request.POST.get("send_at", "")
        try:
            send_at = timezone.make_aware(datetime.strptime(raw, "%Y-%m-%dT%H:%M"))
        except ValueError:
            messages.error(request, "Pick a date and time to send.")
            return redirect("campaign_detail", pk=c.pk)
        if send_at <= timezone.now():
            messages.error(request, "That time has already passed. Pick a time in the future, or send now.")
            return redirect("campaign_detail", pk=c.pk)
        c.send_at, c.status = send_at, Campaign.Status.SCHEDULED
        c.save(update_fields=["send_at", "status"])
        messages.success(request, f"Scheduled for {timezone.localtime(send_at):%A, %B %-d at %-I:%M %p}.")
    else:
        c.send_at = timezone.now()
        c.save(update_fields=["send_at"])
        emailing.start_sending(c)
        messages.success(request, f"Sending to {count} people now. This page updates as it goes.")
    return redirect("campaign_detail", pk=c.pk)


@login_required
@require_POST
def campaign_unschedule(request, pk):
    c = campaign_or_404(request, pk)
    if c.status == Campaign.Status.SCHEDULED:
        c.status, c.send_at = Campaign.Status.DRAFT, None
        c.save(update_fields=["status", "send_at"])
        messages.success(request, "Unscheduled. It's a draft again.")
    return redirect("campaign_detail", pk=c.pk)


@login_required
@require_POST
def campaign_stop(request, pk):
    c = campaign_or_404(request, pk)
    if c.status == Campaign.Status.SENDING:
        left = c.recipients.filter(status=CampaignRecipient.Status.QUEUED).update(
            status=CampaignRecipient.Status.SKIPPED, error="Stopped before sending")
        c.status, c.finished_at = Campaign.Status.CANCELED, timezone.now()
        c.save(update_fields=["status", "finished_at"])
        messages.success(request, f"Stopped. {left} emails were not sent.")
    return redirect("campaign_detail", pk=c.pk)


@login_required
@require_POST
def campaign_duplicate(request, pk):
    c = campaign_or_404(request, pk)
    copy = Campaign.objects.create(
        name=f"Copy of {c.name}"[:160], layout=c.layout, subject=c.subject, preheader=c.preheader,
        headline=c.headline, hero_image=c.hero_image, intro=c.intro, button_label=c.button_label,
        button_url=c.button_url, sections=[dict(s) for s in c.sections or []], signoff=c.signoff,
        subscribers_only=c.subscribers_only, kinds=c.kinds, created_by=request.user)
    messages.success(request, "Copied. Change what you need, then send.")
    return redirect("campaign_edit", pk=copy.pk)


@login_required
@require_POST
def campaign_delete(request, pk):
    c = campaign_or_404(request, pk)
    if c.status in (Campaign.Status.DRAFT, Campaign.Status.SCHEDULED):
        c.delete()
        messages.success(request, "Draft deleted.")
        return redirect("email_home")
    messages.error(request, "Sent emails stay on record and can't be deleted.")
    return redirect("campaign_detail", pk=c.pk)


@login_required
def campaign_progress(request, pk):
    """Small piece of the detail page, refreshed while sending."""
    c = campaign_or_404(request, pk)
    return render(request, "studio/email/_progress.html", {"c": c, "stats": emailing.stats(c)})


# ---------- public pages under /e/ (Cloudflare Access must let these through) ----------

GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")


@csrf_exempt
@never_cache
def public_unsubscribe(request, token):
    r = get_object_or_404(CampaignRecipient, token=token)
    # Inbox "Unsubscribe" buttons (RFC 8058) post here with no page and no CSRF token.
    if request.method == "POST":
        emailing.unsubscribe(r)
        if request.POST.get("List-Unsubscribe") == "One-Click":
            return HttpResponse("Unsubscribed.", content_type="text/plain")
        return render(request, "studio/email/unsubscribe.html", {"done": True, "r": r})
    return render(request, "studio/email/unsubscribe.html", {"done": bool(r.unsubscribed_at), "r": r})


@never_cache
def public_open(request, token):
    CampaignRecipient.objects.filter(token=token, opened_at=None).update(opened_at=timezone.now())
    return HttpResponse(GIF, content_type="image/gif")


@never_cache
def public_view(request, token):
    r = get_object_or_404(CampaignRecipient.objects.select_related("campaign"), token=token)
    _, html_body, _ = emailing.render(r.campaign, r)
    return HttpResponse(html_body.replace(f'src="{emailing.base_url()}/e/o/{r.token}.gif"', 'src=""'))


@never_cache
def public_web_copy(request, token):
    """The email in a browser, from a copy not tied to one person (a test send)."""
    c = emailing.campaign_from_web_token(token)
    if not c:
        raise Http404
    _, html_body, _ = emailing.render(c, None)
    return HttpResponse(html_body)


@cache_control(public=True, max_age=60 * 60 * 24 * 30)
def public_image(request, token, ext=None):
    img = EmailImage.objects.filter(token=token).only("data", "content_type").first()
    if not img:
        raise Http404
    return HttpResponse(bytes(img.data), content_type=img.content_type)


@cache_control(public=True, max_age=60 * 60 * 24)
def public_logo(request):
    path = finders.find("studio/email-logo.png")
    if not path:
        raise Http404
    return FileResponse(open(path, "rb"), content_type="image/png")
