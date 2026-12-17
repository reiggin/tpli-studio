1.0 beta14 (December 2026)

- "View in your browser" now works in test emails too.

1.0 beta13 (December 2026)

- Fixed "Are you sure?" questions (like deleting a draft) appearing twice.

1.0 beta12 (December 2026)

- Email can use Postmark's unsubscribe link and one-click headers instead of Studio's (EMAIL_UNSUBSCRIBE=postmark). Studio copies Postmark's unsubscribes and bounces into its own do-not-email list every 15 minutes, so the counts and the contact pages stay right.
- Emails are tagged in Postmark's activity (studio-<number>, studio-test) so they're easy to find.

1.0 beta11 (December 2026)

- New Email section for newsletters and announcements to contacts. Two brand templates (newsletter with up to six sections, and a single announcement), pictures, buttons, and {first_name}. Preview on desktop and phone, send yourself a test, send now or schedule. Sends in the background at your email service's pace, with sent, opened and unsubscribed counts. One-click unsubscribe in every email; unsubscribed addresses are never emailed again.
- Contacts: tick contacts, or select every contact that matches a search, and change them together: newsletter on or off, contact type, or delete.
- Back to contacts (and back to leads) returns to the list with your search and scroll position.
- Contact page shows when someone unsubscribed.
- Restored the README, which an earlier update emptied by mistake.

1.0 beta10 (December 2026)

- Contact imports now fix names and addresses that arrive in ALL CAPS or all lowercase (JOHN SMITH becomes John Smith; 123 MAIN ST NW becomes 123 Main St NW). Mixed case like McDonald or DeLuca is left as typed.
- New cleanup command for contacts already imported: python manage.py fix_capitalization (preview), then add --apply to save.

1.0 beta9 (December 2026)

- New colors from The Plumb Line brand: slate for buttons and the current item, blush for highlights, linen for the page background and mist for quiet fills. Dark mode now uses deep slate instead of brown.
- Calendar dots: project is slate, birthday is blush, holiday is mist.
- Every text color passes the readability (contrast) standard on its background.

1.0 beta8 (December 2026)

- Fixed the browser tab icon missing on the Today page. The site now answers the standard /favicon.ico address too.

1.0 beta7 (December 2026)

- Dark mode. Turn it on or off from the menu under your name. Your choice is saved to your login, so it follows you to every computer and phone.
- On dark mode the sidebar and sign-in page use the all-white TPLI logo from the brand set.
- The Schedule legend colors now match the bars on the chart.

1.0 beta6 (December 2026)

- More breathing room between the sidebar menu items.
- The month calendar sits at the bottom of the sidebar, just above your name.

1.0 beta5 (December 2026)

- Tighter sidebar: a one-line My day box, closer menu spacing and a smaller month calendar, so everything fits on a laptop screen.
- Your name menu stays pinned to the bottom of the sidebar. On a short screen the rest scrolls behind it.
- "Studio" is centered under the logo.

1.0 beta4 (December 2026)

Phones get everything the desktop has.

- The phone menu now holds My day, the month calendar and your name menu (Settings, Admin, What's new, Sign out).
- Tables (project list, time, billing, leads, contacts, CSV column matching) turn into cards on a phone.
- Project tabs and filter switches scroll sideways instead of wrapping.
- Project pages on a phone have a stage picker with the stage names.
- Task buttons sit under the task name, and checkboxes and calendar days are bigger to tap.
- Phases and milestones have an Edit page, so dates can be changed without dragging the chart.
- Billing no longer runs off the side of the screen.

1.0 beta3 (December 2026)

- Contacts: Import from CSV. Choose a file, check how each column matches a Studio field (Studio guesses from the
  column names), preview the first few, choose what to do with contacts already in Studio, then import.
  A summary lists what was added, filled in or skipped, and why. Owner and Admin only.
- Contacts have a birthday (year optional).
- Sidebar calendar: the month at a glance with dots for project dates, contact birthdays and federal holidays.
  Click a day for its page: what's on that day, the tasks due, and the next two weeks.
- The TPLI logo now sits at the top of the sidebar and the sign-in page, with "Studio" under it.
- New favicon: the plumb bob from the logo, in the brand slate and blush.
- Settings, Admin, What's new and Sign out moved into a menu that opens from your name at the bottom of the sidebar.

1.0 beta2 (December 2026)

New look. Nothing about how the portal works changed.

- Bolder, warmer design: a new typeface (Plus Jakarta Sans), big numbers, one clay accent color, roomier cards.
- New sidebar with icons, a "My day" card showing what is due, and your name and role at the bottom.
- Today opens with four status tiles: Overdue, Due today, Check in, Stalled.
- Projects board cards carry a colored edge for health, with "On track", "Needs a look" or "At risk" spelled out.
- Project pages show the stage as a track grouped by phase, and the tabs are a single switcher.
- Progress bars are split into blocks so hours used reads at a glance.
- Signing in while already signed in now goes straight to Today.

1.0 beta1 (December 2026)

First version: projects, tasks and time.

- Today screen for each person: overdue, due today, waiting on others, coming up, ready for the next stage, stalled projects, milestones this week, lead follow-ups.
- Projects board by phase and a sortable list, with a health dot and its reason on every project.
- The 11 TPLI stages. Moving into a stage adds that stage's tasks from the project template. Moving past open tasks asks first. Design revision rounds are counted.
- Three starter templates: Consult only, Full design (hourly), Design + project oversight.
- Tasks with owner, due date, priority, waiting on someone with a follow-up date, and repeats.
- Schedule (Gantt) with phases, milestones and task dates. Drag to reschedule.
- Time tracking: one-click timer, manual entries, weekly timesheet, rounding up to 15 minutes, the rate saved on each entry.
- Fee lines: fixed, installments, hourly, hourly with a cap. Budget bars and warnings. Effective hourly rate on flat fees.
- Billing review: approve, invoice summary for QuickBooks Online, mark billed with the invoice number. Billed time locks.
- Leads with a public inquiry form, and one-step "make it a project".
- Contacts for clients, contractors, vendors and trades.
- Private calendar feed per person for Google Calendar.
- Roles: Owner, Admin, Designer.
