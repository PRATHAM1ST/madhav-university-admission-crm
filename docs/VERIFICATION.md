# Local verification

The site at `http://localhost:8000/admissions` runs Frappe 15.126.0, Frappe CRM 1.92.0 (`638bf3db23e7142870819a213368e028866b79b1`) and `university_communications` 0.1.0. The workflow uses MariaDB 10.11 and Redis 7. The base image digest is `sha256:6cc37766cc4ac361c0a163e3b3a2cebf4a14fe189f768249efaaf7c5f4a0393e`.

- Installed Frappe CRM and the custom app, seeded fictional records, and repeated migration on the local site. A second Frappe site runs tests separately from the demo.
- Passed five pure Python rule tests and 17 Frappe database integration tests. Coverage includes consent revocation, queued template edits, direct document permissions, duplicate commands, receipts in reverse order, timeout reconciliation, worker recovery, campaign approval, call projection and follow-up dates.
- Signed in over HTTP with separate manager and counsellor accounts. Manager provider and campaign endpoints returned data. A counsellor received HTTP 403 for an unassigned lead through both the custom API and native REST, and for the manager provider endpoint.
- Built Vue with Frappe UI 1.3.0 and the official Tailwind preset. The build reported a bundle size advisory. The desktop and 390-pixel layouts rendered from the real local site. Mobile navigation, lead details and dialogs were exercised. The timeline showed saved notes and dummy receipt statuses from the Redis worker, including WhatsApp and SMS delivery and a completed call.
- Review was performed in this session. The independent reviewer could not run because the workspace had exhausted its agent credits.

This verification covers the local dummy implementation. Live accounts, provider credentials, webhook security, recording playback, billing, production load and recovery remain to be qualified.
