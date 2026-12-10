# TPLI Studio roadmap

Planning doc: https://claude.ai/artifact/K5WRqUwUNFeFjf432yycu3
Whiteboard: https://claude.ai/artifact/Aqxmh14jivt5tkStZHi3RV

Each phase ends at a gate. Mydoma keeps running until Phase 3 ends.

## Phase 1: projects, tasks and time (built in 1.0 beta1)

Gate: every active project runs here, with no side lists.

Firm rules confirmed with Amy (Dec 2026): two hourly rates (design and oversight), adjustable per client;
admin time is non-billable; the $249 consult is not credited to the design fee; time rounds up to 15 minutes;
hourly clients are invoiced monthly; agreements include two design revision rounds.

Possible follow-ups inside Phase 1:
- Two-way Google Calendar sync (consults booked on the calendar appear on the project).
- Daily email digest of what changed (needs an email sending service).
- Task-to-task dependencies on the Gantt chart.
- Template editing outside Admin.

## Phase 2: client-facing

Gate: first proposal signed and first invoice drafted in QuickBooks.

- Proposals with a fee schedule, built from the project's fee lines.
- Agreements with e-signature (simple accept with an audit trail; self-hosted Documenso for formal agreements).
- Client portal with secure links: review and sign proposals, see updates. (Needs a Cloudflare Access bypass for its path.)
- QuickBooks Online sync: customers, service items, draft invoices from approved hours.
- Branded email for proposals, invoices and updates (Postmark, Amazon SES or similar, with SPF and DKIM on tplistudio.com).

## Phase 3: product side

Gate: Mydoma data moved over and the subscription cancelled.

- Product clipper (Chrome extension) and product library.
- Selections and specs on a project, with client approval in the portal.
- Newsletter list synced to Constant Contact.
