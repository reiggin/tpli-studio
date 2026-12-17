"""Fix ALL CAPS or all-lowercase contact names and addresses.

    python manage.py fix_capitalization          # preview only, changes nothing
    python manage.py fix_capitalization --apply  # save the changes
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from studio.models import Contact
from studio.textcase import fix_address, fix_name


class Command(BaseCommand):
    help = "Fix capitalization on contact names and addresses that are ALL CAPS or all lowercase."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Save the changes. Without it, only a preview.")

    def handle(self, *args, apply=False, **opts):
        changed = 0
        with transaction.atomic():
            for c in Contact.objects.order_by("name"):
                new_name, new_addr = fix_name(c.name), fix_address(c.address)
                if (new_name, new_addr) == (c.name, c.address):
                    continue
                changed += 1
                if new_name != c.name:
                    self.stdout.write(f"  name:    {c.name}  ->  {new_name}")
                if new_addr != c.address:
                    self.stdout.write(f"  address: {c.address}  ->  {new_addr}")
                if apply:
                    c.name, c.address = new_name, new_addr
                    c.save(update_fields=["name", "address"])
        total = Contact.objects.count()
        if apply:
            self.stdout.write(self.style.SUCCESS(f"Fixed {changed} of {total} contacts."))
        else:
            self.stdout.write(f"{changed} of {total} contacts would change. Nothing saved yet. "
                              "Run again with --apply to save.")
