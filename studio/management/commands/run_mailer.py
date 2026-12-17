"""The background sender for newsletters and announcements.

Runs in its own container (see docker-compose.yml). It starts scheduled campaigns when their
time comes and sends waiting emails at EMAIL_RATE_PER_MINUTE.

    python manage.py run_mailer          # keep running
    python manage.py run_mailer --once   # one pass, then stop
"""
import time

from django.core.management.base import BaseCommand
from django.db import OperationalError, ProgrammingError, close_old_connections

from studio import emailing


class Command(BaseCommand):
    help = "Send queued newsletter emails and start scheduled ones."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, once=False, **opts):
        self.stdout.write("Mailer started.")
        last_sync = 0.0
        while True:
            close_old_connections()
            try:
                started = emailing.promote_scheduled()
                if started:
                    self.stdout.write(f"Started {started} scheduled campaign(s).")
                if time.monotonic() - last_sync > 15 * 60 or once:
                    last_sync = time.monotonic()
                    try:
                        added = emailing.sync_postmark_suppressions()
                        if added:
                            self.stdout.write(f"Copied {added} unsubscribe(s) or bounce(s) from Postmark.")
                    except Exception as e:  # Postmark unreachable or token wrong: keep sending, try again later
                        self.stdout.write(f"Couldn't read Postmark's unsubscribes: {e}")
                sent = emailing.send_batch()
                if sent:
                    self.stdout.write(f"Sent {sent} email(s).")
            except (OperationalError, ProgrammingError) as e:
                # The database is still starting, or the app hasn't finished its first migration.
                self.stdout.write(f"Waiting for the database: {e}".splitlines()[0])
                sent = 0
            if once:
                return
            if not sent:
                time.sleep(15)
