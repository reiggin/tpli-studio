# TPLI Studio

Version 1.0 beta13. See `CHANGELOG.md` and `docs/ROADMAP.md`.

The project portal for The Plumb Line Interiors. It carries every project from first inquiry to close, for Amy, her admin and any designers she adds. It runs on the Unraid server next to the TPLR CRM, at **https://tplistudio.com**.

## What works today (Phase 1: projects, tasks and time)

- **Today.** Each person's home screen: overdue, due today, waiting on others, coming up, projects ready for the next stage, stalled projects, this week's milestones, lead follow-ups. A running timer stays pinned at the top.
- **Projects.** A board by phase (Win the client, Design, Deliver, Close out) or a sortable list. Each card shows a green, amber or red dot with the reason, hours against budget, and the next task.
- **Project page.** One click moves a project through the 11 stages. Moving into a stage adds that stage's tasks from the project's template. Moving forward past open tasks asks first. Tabs for tasks, the schedule (Gantt: phases, milestones, task dates; drag to reschedule), time and fees. Notes and activity, the client, contractors and vendors.
- **Tasks.** Owner, due date, priority, "waiting on" with a follow-up date, weekly or monthly repeats, one-click done and snooze.
- **Time.** One-click timer from anywhere, manual entries (1:30, 1.5 or 90m), weekly timesheet. Time rounds up to the firm's increment (15 minutes). Each entry keeps the rate in force when it was logged.
- **Fees.** Fixed, fixed in installments, hourly, and hourly with a cap, mixed on one project. Budget bars and warnings at 75% and 90%. Flat-fee lines show the effective hourly rate.
- **Billing.** Review unbilled hours, approve them, print an invoice summary to type into QuickBooks Online, then mark them billed with the invoice number. Billed time locks.
- **Leads.** A public inquiry form at `tplistudio.com/intake/` for the TPLI website. Leads track the phone consult, then become a project (with the client contact, fee lines and first tasks) at the in-person consult.
- **Calendar.** A month in the sidebar with project dates, contact birthdays and federal holidays. Click a day for its page.
- **Contacts import.** Bring in a CSV from Mydoma, Google Contacts, Outlook or a spreadsheet, matching each column before anything is saved.
- **Calendar feed.** Each person gets a private link Google Calendar can subscribe to: their due dates and their projects' milestones.
- **Email.** Newsletters and announcements to contacts, built from two brand templates. Preview on desktop and phone, send yourself a test, then send now or schedule it. Every email has the firm's mailing address and a one-click unsubscribe; unsubscribed addresses are never emailed again, even if a later import says otherwise. Sent, opened and unsubscribed counts per email.
- **Contacts in bulk.** Tick contacts, or select every contact matching a search, then sign them up for the newsletter, take them off, change their type or delete them.
- **Roles.** Owner and Admin see everything, including rates and money. A Designer sees only the projects they lead or are on, and no dollar amounts.

## Set up on Unraid

You need the Unraid server, the Cloudflare account that holds `tplistudio.com`, and about 30 minutes.

### 1. Make the tunnel in Cloudflare

1. In Cloudflare, open **Zero Trust > Networks > Tunnels > Create a tunnel**. Choose **Cloudflared**. Name it `tpli-studio`. (Use a new tunnel. Do not reuse the CRM's.)
2. Copy the **token** (the text after `--token`, starting with `eyJ`).
3. Add a **public hostname**: leave **Subdomain empty**, domain `tplistudio.com`, service type **HTTP**, URL `web:8000`.

### 2. Lock it with Cloudflare Access

1. **Access > Applications > Add an application > Self-hosted.** Name `TPLI Studio`, domain `tplistudio.com` with no path. Policy: **Allow**, include **Emails**: Amy's, her admin's and yours. Login method: **One-time PIN**.
2. Add a second self-hosted application named `TPLI Studio public pages` with **three** destinations: `tplistudio.com/intake`, `tplistudio.com/cal` and `tplistudio.com/e`. Policy: **Bypass**, include **Everyone**. The inquiry form must be open to the public, Google Calendar must be able to read the calendar feeds, and people who get your emails must be able to see the pictures and unsubscribe (`/e`). (Each feed link has its own long secret.)

### 3. Put the app on the server

In the Unraid web terminal:

```
mkdir -p /mnt/user/appdata/tpli-studio
cd /mnt/user/appdata/tpli-studio
git clone https://github.com/reiggin/tpli-studio app
cd app
cp .env.example .env
PW=$(openssl rand -hex 24)
KEY=$(openssl rand -hex 50)
sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$KEY|; s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$PW|; s|^DATABASE_URL=.*|DATABASE_URL=postgres://tplistudio:$PW@db:5432/tplistudio|" .env
chmod 600 .env
nano .env
```

The repo is private, so `git clone` needs a login. Either add a read-only **deploy key** for this repo in GitHub (the same way the CRM's `update.sh` pulls), or download the ZIP from GitHub and copy it into `app`.

In `nano`, paste the tunnel token into `CLOUDFLARE_TUNNEL_TOKEN`. Ctrl+O, Enter, Ctrl+X to save.

### 4. Start it

```
docker compose up -d --build
docker compose logs -f web
```

Wait for "Listening at", then Ctrl+C. The containers are named `tpli-web-1`, `tpli-db-1` and so on, so they never collide with the CRM's `app-*` containers.

### 5. Make the first login

```
docker exec -it tpli-web-1 python manage.py createsuperuser
```

That login is the Owner. Go to `https://tplistudio.com`, sign in, then open **Admin**:

1. **Services (rate card):** set the hourly rate for Design and Project oversight. Admin is non-billable. The $249 consult is a fixed fee on the templates.
2. **Users:** add Amy's admin. Under "Role in TPLI Studio", choose **Admin**. Give each person an email that matches their Cloudflare Access email.
3. **Project templates:** three starters are loaded (Consult only, Full design, Design + project oversight). Edit the tasks for each stage to match how Amy works.
4. **Firm settings:** 15-minute rounding, 7 days to count as stalled, budget warnings at 75% and 90%. Change if needed.

Then link the TPLI website's "Start your project" button to `https://tplistudio.com/intake/`.

## Email setup (newsletters and announcements)

1. **Pick an email service** that sends over SMTP: Amazon SES, Postmark, Brevo or Mailgun all work. Don't use a regular Gmail or Outlook mailbox for this: they cap daily sends and can lock the account for bulk email.
2. **Verify your sending domain** with that service. It gives you SPF, DKIM (and usually DMARC) records: add them in Cloudflare, DNS, for the domain you send from. Without them, emails land in spam.
3. **Add the SMTP settings to `.env`** (see the Email block in `.env.example`): `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`, and `EMAIL_RATE_PER_MINUTE` under your service's limit. Then run `bash update.sh`.
4. **In Studio, Admin, Firm settings**: the sender name, from and reply-to addresses, and the **mailing address** (a street address or PO box). The law (CAN-SPAM) requires it in every newsletter; Studio won't send without it.
5. **In Cloudflare Access**, add `tplistudio.com/e` to the `TPLI Studio public pages` app (step 2 above). Without it, pictures and the unsubscribe link won't open for people who get your emails.

**Postmark:** use the Broadcast stream's SMTP token (Access Key as the user, Secret Key as the password) with `EMAIL_HOST=smtp-broadcasts.postmarkapp.com`. Set `EMAIL_UNSUBSCRIBE=postmark` so emails use Postmark's own unsubscribe link, plus `POSTMARK_SERVER_TOKEN` and `POSTMARK_STREAM` so Postmark's unsubscribes and bounces copy into Studio every 15 minutes.

The `mailer` container sends in the background. To see what it's doing: `docker logs -f tpli-mailer-1`.

## Update

```
cd /mnt/user/appdata/tpli-studio/app && bash update.sh
```

`update.sh` pulls the newest code and rebuilds. Database changes apply by themselves at start.

## Backups

- The backup container saves a full database dump every 24 hours to `/mnt/user/appdata/tpli-studio/backups` and keeps 30 days.
- **Copy that folder off-site**, the same as the CRM's backups (add it to the same rclone or User Scripts job).
- Restore:

```
gunzip -c /mnt/user/appdata/tpli-studio/backups/tplistudio-YYYYMMDD-HHMM.sql.gz | docker exec -i tpli-db-1 psql -U tplistudio tplistudio
```

If you use the Appdata Backup plugin, set the backup container (`tpli-backup-1`) to Skip, so the same folder is not backed up twice.

## Security rules

- Never open a router port for this app. Only the tunnel reaches the internet.
- Keep `.env` private. It holds the database password and the secret key.
- Only `/intake/`, `/cal/` and `/e/` bypass Cloudflare Access. Everything else needs an Access login and a Studio login.

## Run it on a laptop (for development)

```
pip install -r requirements.txt
DJANGO_DEBUG=1 python manage.py migrate
DJANGO_DEBUG=1 python manage.py seed_defaults
DJANGO_DEBUG=1 python manage.py createsuperuser
DJANGO_DEBUG=1 python manage.py runserver
DJANGO_DEBUG=1 python manage.py test studio
```
