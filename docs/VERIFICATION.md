# Local verification

The site at `http://localhost:8000/admissions` runs Frappe 15.126.0, Frappe CRM 1.92.0 (`638bf3db23e7142870819a213368e028866b79b1`) and `university_communications` 0.1.0. The workflow uses MariaDB 10.11 and Redis 7. The base image digest is `sha256:6cc37766cc4ac361c0a163e3b3a2cebf4a14fe189f768249efaaf7c5f4a0393e`.

- Installed Frappe CRM and the custom app, seeded fictional records, and repeated migration on the local site. A second Frappe site runs tests separately from the demo.
- Passed five pure Python rule tests and 17 Frappe database integration tests. Coverage includes consent revocation, queued template edits, direct document permissions, duplicate commands, receipts in reverse order, timeout reconciliation, worker recovery, campaign approval, call projection and follow-up dates.
- Signed in over HTTP with separate manager and counsellor accounts. Manager provider and campaign endpoints returned data. A counsellor received HTTP 403 for an unassigned lead through both the custom API and native REST, and for the manager provider endpoint.
- Built Vue with Frappe UI 1.3.0 and the official Tailwind preset. The build reported a bundle size advisory. The desktop and 390-pixel layouts rendered from the real local site. Mobile navigation, lead details and dialogs were exercised. The timeline showed saved notes and dummy receipt statuses from the Redis worker, including WhatsApp and SMS delivery and a completed call.

This verification covers the local dummy implementation. Live accounts, provider credentials, webhook security, recording playback, billing, production load and recovery remain to be qualified.

## Engineering review implementation

The review was reconciled against base commit `ba69f6b1d0bed0e1bc76b62e8b28abc68ecddd23`. The checkout already had a handwritten API catalogue, an outbox with worker and receipt handling, role-scoped leads, agent call reservation checks and reusable WhatsApp UI. The changes build on those entry points.

- `python -m unittest discover -s tests -q` passed 15 rule and adapter tests.
- `docker compose exec -T app bash /workspace/scripts/test-site.sh` applied the additive call fields on the disposable Frappe site and passed 73 integration tests. The new coverage includes the WhatsApp window boundary, stale SMS previews, busy-owner waiting, duplicate answer, scoped intake drafts and visibility across search and inbox.
- `npm --prefix frontend run build` succeeded. Vite reported its existing advisory for a JavaScript chunk above 500 kB.
- `node frontend/tests/founder.mjs` passed against the local demo with `UC_E2E_BROWSER_CHANNEL=chrome`. It used separate manager, counsellor, reviewer and guest sessions and exercised the shared inbox, search, developer reference, call navigation, WhatsApp, SMS and mobile consent flow.
- Separate Chrome checks selected a dashboard programme, reloaded its URL, opened the Call Center on the filtered route and removed the filter chip. An inbound call waited while its owner was busy, rang after the worker promoted it, and appeared in the owner's wrap-up queue after answer and end.
- `python scripts/generate_openapi.py --check` validated the generated API contract against its registry.

The simulated queue uses a single intake pool and keeps matched callers with their assigned counsellor until timeout. The OpenAPI contract covers the supported workspace subset of the discovered RPCs. Live provider bridging and account-specific overflow remain separate rollout work.

## Command palette

- Chrome passed the desktop and 390-pixel mobile palette, Ctrl+K toggle, automatic search focus, arrow-key selection, Enter, nested lead-stage actions, Backspace, and opening the native Create Contact form.
- Chrome opened a matching counselling note directly in the lead timeline and returned to all activity through the timeline link.
- The complete founder browser workflow passed. The disposable Frappe suite passed 74 tests, including phone-format matching, recent lead permissions, and the activity search and timeline boundary.
