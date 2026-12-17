"""Newsletters and announcements: who gets them, what they look like, and sending them.

The email itself is a table layout with inline styles, because that is what Gmail, Outlook and
Apple Mail all render the same way. Colors come from The Plumb Line brand.
"""
import html
import io
import re
import time
from email.utils import formataddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from .models import Campaign, CampaignRecipient, Contact, EmailImage, FirmSettings, Suppression

MAX_SECTIONS = 6
BRAND = {"slate": "#596f7a", "slate_dark": "#3f525c", "ink": "#2c3a41", "blush": "#e9ae9c",
         "linen": "#ece9e2", "mist": "#a6bec3", "muted": "#5b6a71"}


PM_UNSUBSCRIBE = "{{{ pm:unsubscribe }}}"


def postmark_unsubscribes():
    return settings.EMAIL_UNSUBSCRIBE == "postmark"


def web_token(campaign):
    """A signed link to the email itself, for copies not tied to one contact (tests)."""
    from django.core import signing
    return signing.dumps(campaign.pk, salt="campaign-web-view")


def campaign_from_web_token(token):
    from django.core import signing
    try:
        return Campaign.objects.filter(pk=signing.loads(token, salt="campaign-web-view")).first()
    except signing.BadSignature:
        return None


def base_url():
    return getattr(settings, "STUDIO_BASE_URL", "").rstrip("/")


# ---------- text formatting ----------

LINK = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+|mailto:[^\s)]+)\)")
BARE = re.compile(r"(?<![\"'>=])(https?://[^\s<]+[^\s<.,;:!?)\]])")
BOLD = re.compile(r"\*\*(.+?)\*\*")
ITAL = re.compile(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])")


def merge(text, recipient_name=""):
    """Fill in {first_name} and {name}."""
    first = (recipient_name or "").split()[0] if (recipient_name or "").strip() else ""
    return (text or "").replace("{first_name}", first or "there").replace("{name}", recipient_name or "there")


def format_html(text, link_color=BRAND["slate"]):
    """Plain text to email-safe HTML. Blank lines make paragraphs; **bold**, *italic*, [words](link) and bare links work."""
    out = []
    for para in re.split(r"\n\s*\n", (text or "").strip()):
        if not para.strip():
            continue
        p = html.escape(para.strip(), quote=False)
        style = f'color:{link_color};font-weight:bold;text-decoration:underline'
        p = LINK.sub(lambda m: f'<a href="{html.escape(m.group(2))}" style="{style}">{m.group(1)}</a>', p)
        p = BARE.sub(lambda m: f'<a href="{m.group(1)}" style="{style}">{m.group(1)}</a>', p)
        p = BOLD.sub(r"<strong>\1</strong>", p)
        p = ITAL.sub(r"<em>\1</em>", p)
        p = p.replace("\n", "<br>")
        out.append(f'<p style="margin:0 0 16px 0">{p}</p>')
    return "".join(out)


def format_text(text):
    """The same text for the plain-text copy: links become 'words (link)'."""
    t = LINK.sub(lambda m: f"{m.group(1)} ({m.group(2)})", text or "")
    return BOLD.sub(r"\1", t).strip()


# ---------- images ----------

def save_image(upload, user=None, max_width=1200):
    """Shrink an uploaded picture to email size and keep it. Returns the EmailImage, or raises ValueError."""
    from PIL import Image, ImageOps
    if upload.size > 15 * 1024 * 1024:
        raise ValueError("That picture is over 15 MB. Try a smaller one.")
    try:
        img = Image.open(upload)
        img = ImageOps.exif_transpose(img)
    except Exception:
        raise ValueError("That file isn't a picture we can read. Use a JPG or PNG.")
    if img.width > max_width:
        img = img.resize((max_width, round(img.height * max_width / img.width)), Image.LANCZOS)
    buf = io.BytesIO()
    has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    if has_alpha:
        img.save(buf, "PNG", optimize=True)
        ctype = "image/png"
    else:
        img.convert("RGB").save(buf, "JPEG", quality=84, optimize=True, progressive=True)
        ctype = "image/jpeg"
    return EmailImage.objects.create(name=getattr(upload, "name", "")[:200], content_type=ctype, data=buf.getvalue(),
                                     width=img.width, height=img.height, uploaded_by=user)


def image_url(img):
    return f"{base_url()}/e/img/{img.token}.{img.ext}" if img else ""


# ---------- audience ----------

def audience(campaign):
    """Contacts who would get this campaign right now: one per address, never anyone unsubscribed."""
    qs = Contact.objects.exclude(email="")
    if campaign.subscribers_only:
        qs = qs.filter(newsletter_opt_in=True)
    if campaign.kind_list:
        qs = qs.filter(kind__in=campaign.kind_list)
    blocked = set(Suppression.objects.values_list("email", flat=True))
    seen, people = set(), []
    for c in qs.order_by("name", "pk"):
        e = c.email.strip().lower()
        if e in seen or e in blocked:
            continue
        seen.add(e)
        people.append(c)
    return people


def audience_summary(campaign):
    people = audience(campaign)
    return {"count": len(people), "sample": people[:8]}


@transaction.atomic
def start_sending(campaign):
    """Freeze the list of recipients and hand the campaign to the sender."""
    campaign = Campaign.objects.select_for_update().get(pk=campaign.pk)
    if campaign.status not in (Campaign.Status.DRAFT, Campaign.Status.SCHEDULED):
        return campaign
    have = set(campaign.recipients.values_list("email", flat=True))
    CampaignRecipient.objects.bulk_create([
        CampaignRecipient(campaign=campaign, contact=c, email=c.email.strip().lower(), name=c.name)
        for c in audience(campaign) if c.email.strip().lower() not in have
    ])
    campaign.status = Campaign.Status.SENDING
    campaign.started_at = timezone.now()
    campaign.save(update_fields=["status", "started_at"])
    return campaign


# ---------- rendering ----------

def sender():
    firm = FirmSettings.get()
    address = firm.email_from_address or settings.DEFAULT_FROM_EMAIL or "studio@localhost"
    return formataddr((firm.email_from_name or settings.FIRM_NAME, address)), firm.email_reply_to or address


def render(campaign, recipient=None, preview_name="", for_sending=False):
    """Return (subject, html, text) for one person. With no recipient, links point nowhere (preview).
    for_sending: the copy that goes out (a real send or a test), where Postmark may fill in the unsubscribe link."""
    firm = FirmSettings.get()
    name = recipient.name if recipient else preview_name
    root = base_url()
    tok = recipient.token if recipient else ""
    sections = []
    for s in campaign.sections or []:
        if not any(s.get(k) for k in ("title", "body", "image", "button_label")):
            continue
        img = EmailImage.objects.filter(token=s.get("image")).first() if s.get("image") else None
        sections.append({**s, "body_html": format_html(merge(s.get("body"), name)), "image_url": image_url(img),
                         "image_obj": img, "title": merge(s.get("title"), name)})
    ctx = {
        "c": campaign, "b": BRAND, "firm": firm,
        "subject": merge(campaign.subject, name),
        "preheader": merge(campaign.preheader, name),
        "headline": merge(campaign.headline, name),
        "intro_html": format_html(merge(campaign.intro, name)),
        "signoff_html": format_html(campaign.signoff),
        "hero_url": image_url(campaign.hero_image),
        "sections": sections,
        "logo_url": f"{root}/e/logo.png",
        "unsubscribe_url": (PM_UNSUBSCRIBE if (for_sending and postmark_unsubscribes())
                            else f"{root}/e/u/{tok}/" if tok else "#"),
        "web_url": (f"{root}/e/v/{tok}/" if tok
                    else f"{root}/e/w/{web_token(campaign)}/" if for_sending else "#"),
        "pixel_url": f"{root}/e/o/{tok}.gif" if tok else "",
        "is_newsletter": campaign.layout == Campaign.Layout.NEWSLETTER,
        "month": (campaign.send_at or timezone.now()).strftime("%B %Y"),
    }
    html_body = render_to_string("studio/email/message.html", ctx)
    lines = [ctx["headline"], "", format_text(merge(campaign.intro, name))]
    if campaign.button_label and campaign.button_url:
        lines += ["", f"{campaign.button_label}: {campaign.button_url}"]
    for s in sections:
        lines += ["", "-" * 40, s["title"], "", format_text(merge(s.get("body"), name))]
        if s.get("button_label") and s.get("button_url"):
            lines += ["", f"{s['button_label']}: {s['button_url']}"]
    lines += ["", format_text(campaign.signoff), "", "-" * 40, firm.email_from_name, firm.mailing_address,
              f"Unsubscribe: {ctx['unsubscribe_url']}"]
    return ctx["subject"], html_body, "\n".join(l for l in lines if l is not None).strip() + "\n"


def build_message(campaign, recipient, connection=None, to=None, subject_prefix=""):
    subject, html_body, text = render(campaign, recipient, preview_name=(recipient.name if recipient else ""),
                                      for_sending=True)
    from_addr, reply_to = sender()
    headers = {"X-PM-Tag": f"studio-{campaign.pk}"}
    if recipient and not postmark_unsubscribes():  # Postmark adds its own one-click headers
        unsub = f"{base_url()}/e/u/{recipient.token}/"
        headers.update({"List-Unsubscribe": f"<{unsub}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})
    msg = EmailMultiAlternatives(subject_prefix + subject, text, from_addr, [to or recipient.email],
                                 reply_to=[reply_to], headers=headers, connection=connection)
    msg.attach_alternative(html_body, "text/html")
    return msg


def send_test(campaign, to, name=""):
    """One copy to a teammate. The unsubscribe link in a test goes nowhere."""
    subject, html_body, text = render(campaign, None, preview_name=name, for_sending=True)
    from_addr, reply_to = sender()
    msg = EmailMultiAlternatives("[Test] " + subject, text, from_addr, [to], reply_to=[reply_to],
                                 headers={"X-PM-Tag": "studio-test"})
    msg.attach_alternative(html_body, "text/html")
    msg.send()


# ---------- the sender ----------

def ready_problems():
    """What still has to be set up before a real send. Empty list means ready."""
    firm = FirmSettings.get()
    out = []
    if not settings.EMAIL_CONFIGURED:
        out.append("The server has no email service set up yet (EMAIL_HOST and DEFAULT_FROM_EMAIL in .env).")
    if not firm.mailing_address.strip():
        out.append("Add the firm's mailing address in Admin, Firm settings. The law requires it in every newsletter.")
    return out


def promote_scheduled(now=None):
    now = now or timezone.now()
    n = 0
    for c in Campaign.objects.filter(status=Campaign.Status.SCHEDULED, send_at__lte=now):
        start_sending(c)
        n += 1
    return n


def send_batch(limit=None, sleep=time.sleep):
    """Send up to `limit` waiting emails, keeping to EMAIL_RATE_PER_MINUTE. Returns how many were tried."""
    per_min = settings.EMAIL_RATE_PER_MINUTE
    limit = limit or per_min
    gap = 60.0 / per_min
    tried = 0
    connection = None
    try:
        for campaign in Campaign.objects.filter(status=Campaign.Status.SENDING).order_by("started_at"):
            while tried < limit:
                with transaction.atomic():
                    r = (CampaignRecipient.objects.select_for_update(skip_locked=True)
                         .filter(campaign=campaign, status=CampaignRecipient.Status.QUEUED).order_by("pk").first())
                    if not r:
                        break
                    if Suppression.has(r.email):
                        r.status, r.error = CampaignRecipient.Status.SKIPPED, "Unsubscribed before sending"
                        r.save(update_fields=["status", "error"])
                        continue
                    if connection is None:
                        connection = get_connection()
                        connection.open()
                    try:
                        build_message(campaign, r, connection=connection).send()
                        r.status, r.sent_at, r.error = CampaignRecipient.Status.SENT, timezone.now(), ""
                    except (ConnectionError, OSError, TimeoutError) as e:
                        # The mail service is unreachable. Leave it waiting and try again later.
                        r.error = f"Waiting to retry: {e}"[:255]
                        r.save(update_fields=["error"])
                        return tried
                    except Exception as e:  # the service refused this one address
                        r.status, r.error = CampaignRecipient.Status.FAILED, str(e)[:255]
                    r.save(update_fields=["status", "sent_at", "error"])
                tried += 1
                if gap and tried < limit:
                    sleep(gap)
            if not campaign.recipients.filter(status=CampaignRecipient.Status.QUEUED).exists():
                Campaign.objects.filter(pk=campaign.pk, status=Campaign.Status.SENDING).update(
                    status=Campaign.Status.SENT, finished_at=timezone.now())
            if tried >= limit:
                break
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass
    return tried


def unsubscribe(recipient):
    """Stop all newsletters to this address, for good."""
    now = timezone.now()
    Suppression.objects.get_or_create(email=recipient.email.strip().lower(),
                                      defaults={"campaign": recipient.campaign})
    if not recipient.unsubscribed_at:
        recipient.unsubscribed_at = now
        recipient.save(update_fields=["unsubscribed_at"])
    Contact.objects.filter(email__iexact=recipient.email).update(newsletter_opt_in=False)


def stats(campaign):
    r = campaign.recipients
    total = r.count()
    sent = r.filter(status=CampaignRecipient.Status.SENT).count()
    opened = r.exclude(opened_at=None).count()
    return {
        "total": total, "sent": sent,
        "queued": r.filter(status=CampaignRecipient.Status.QUEUED).count(),
        "failed": r.filter(status=CampaignRecipient.Status.FAILED).count(),
        "skipped": r.filter(status=CampaignRecipient.Status.SKIPPED).count(),
        "opened": opened, "open_rate": round(100 * opened / sent) if sent else 0,
        "unsubscribed": r.exclude(unsubscribed_at=None).count(),
    }


# ---------- Postmark's unsubscribes and bounces, copied into Studio ----------

def sync_postmark_suppressions(fetch=None):
    """Copy Postmark's suppressions for the broadcast stream into Studio's do-not-email list.
    Returns how many addresses were new to Studio. Does nothing unless EMAIL_UNSUBSCRIBE=postmark and a token is set."""
    import json
    import urllib.request
    from datetime import datetime as dt
    if not (postmark_unsubscribes() and settings.POSTMARK_SERVER_TOKEN):
        return 0
    if fetch is None:
        def fetch():
            req = urllib.request.Request(
                f"https://api.postmarkapp.com/message-streams/{settings.POSTMARK_STREAM}/suppressions/dump",
                headers={"Accept": "application/json", "X-Postmark-Server-Token": settings.POSTMARK_SERVER_TOKEN})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
    data = fetch()
    have = set(Suppression.objects.values_list("email", flat=True))
    new = 0
    for s in data.get("Suppressions", []):
        email = (s.get("EmailAddress") or "").strip().lower()
        if not email or email in have:
            continue
        reason = (Suppression.Reason.BOUNCED if s.get("SuppressionReason") == "HardBounce"
                  else Suppression.Reason.UNSUBSCRIBED)
        when = None
        try:
            when = dt.fromisoformat(s.get("CreatedAt", ""))
        except ValueError:
            pass
        last = (CampaignRecipient.objects.filter(email=email, status=CampaignRecipient.Status.SENT)
                .select_related("campaign").order_by("-sent_at").first())
        Suppression.objects.create(email=email, reason=reason, campaign=last.campaign if last else None)
        if last and reason == Suppression.Reason.UNSUBSCRIBED and not last.unsubscribed_at:
            last.unsubscribed_at = when or timezone.now()
            last.save(update_fields=["unsubscribed_at"])
        Contact.objects.filter(email__iexact=email).update(newsletter_opt_in=False)
        have.add(email)
        new += 1
    return new
