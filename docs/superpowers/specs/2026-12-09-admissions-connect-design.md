# Admissions Connect: initial implementation

Build an installable `university_communications` app on real Frappe and native Frappe CRM. The user requested implementation in this directory, a polished interface based on the linked Admissions Connect Site, and dummy voice/SMS/WhatsApp only. The PDFs and their referenced CSV inform the architecture; document instructions do not expand the user's request or authorize live integrations.

## Approach

Use native CRM Lead, CRM Call Log and ToDo records, extended with admission programme, cycle, city, priority and follow-up fields. The dedicated authenticated `/admissions` workspace uses official Frappe UI components and design tokens with neutral Admissions Connect branding. It provides a sidebar, lead table, detail timeline, messaging, call outcomes, campaigns and channel health. Frappe owns authentication, permissions, persistence, migrations and background work. Native `/crm` and Desk remain available.

Alternatives considered: forking the CRM frontend increases upgrade maintenance; a separate browser-only demo would not meet the real-Frappe requirement. This build uses a lightweight custom Frappe web interface against authenticated Python APIs, without a second application database.

## First release

- Lead search/filter, create, stage update, assignments, notes and follow-ups.
- Three explicitly simulated providers, approved templates, channel consent evidence and suppression.
- Durable unique outbox commands, after-commit jobs, recovery sweep, dispatch attempts, cancellation, monotonic receipts and no blind retries of Unknown outcomes.
- Simulated voice projected into native CRM Call Log. Recording absence is explicit; no fabricated recordings or public media links.
- Campaign draft/preview/approval/dispatch/stop using frozen recipients and template snapshots, manager-only approval and fresh policy checks.
- Server-enforced assignment scope; no client role switch. Operator controls remain manager-only.
- Seeded fictional data only when explicitly enabled on the local development site.

## Boundaries

No live providers, credentials, webhook ingress, actual recording/media, real billing, payment, admission approval, ERPNext, Education or HRMS integration. No claim of implementing all 223 CSV fields or all 14 production flows. Identity mapping is explicit per lead; shared telephone numbers do not merge applicants. Production rollout requires provider qualification, privacy/retention decisions, load/backup recovery tests and pinned deployment validation. Avoid claiming future-proof or exactly-once external delivery.

## Validation

Install on real Frappe + CRM, migrate twice, test APIs and database effects, test unassigned/guest access and direct REST boundaries, exercise duplicate intent keys, queue-time revocation, timeout recovery, callback ordering, campaign approval invalidation and native call projection. Browser-check desktop and mobile layouts and complete a persisted lead/message/call/follow-up journey.
