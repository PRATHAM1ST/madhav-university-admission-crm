# Admissions Connect architecture

The app ships a development CRM for admissions counsellors. Its `/admissions` workspace uses Vue and the official Frappe UI design system. The authenticated route serves the Vue assets and an anti-CSRF token. Native CRM Lead, CRM Call Log, Comment and ToDo hold applicant activity. Admissions fields extend the native documents. The unmodified Frappe CRM workspace is available at `/crm`.

The two blueprint PDFs and companion data dictionary informed the model and operating flows. Twelve `UC` DocTypes cover provider accounts, templates, endpoints, consent, suppression, outbox, dispatch attempts, events, recording state, campaigns, recipients and audit. An admissions counsellor sees assigned leads. An admissions manager has site-wide oversight. Shared telephone numbers do not merge distinct applicants.

## Communication lifecycle

1. A command verifies the recipient, role, channel consent, and current template or WhatsApp reply window. It stores a durable intent with a unique idempotency key and schedules a job after commit.
2. A worker rechecks the policy and records its attempt before invoking the dummy adapter. Success creates simulated acceptance and a later delivery or completion event. Refusal and timeout remain distinct. The scheduler recreates missed work and never retries uncertain sends automatically.
3. Receipts are recorded under unique event keys and progress does not regress when delayed lower states arrive. Opt-outs suppress queued work. A call is projected to native CRM Call Log with recording state Absent.
4. Campaign approval freezes the template fingerprint and recipient preview. A separate manager approves it. Queueing checks current eligibility again and preserves per-recipient intent IDs.

## Future provider work

Real channel adapters, verified webhook ingress, approved sender and template onboarding, authenticated recording storage and playback, call-leg accounting, actual billing and tested backup recovery are separate release work. The first release does not implement all proposed fields or the full operating playbook. Teams beyond a single admissions group need explicit team scopes and verification of all installed upstream routes before using applicant data.
