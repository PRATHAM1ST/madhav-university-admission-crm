# Admissions Connect founder MVP

## Executive summary

On 14 December 2026, the local Compose demo completed a browser rehearsal from management dashboard and assignment through WhatsApp, brochure sharing, an Exotel-format call, follow-up, an SMS reminder, consent enforcement and independent campaign approval. The exercise used fictional accounts and applicant records, actual Frappe HTTP responses and the in-process provider fixtures.

## Delivered across three days

| Day | Delivered |
| --- | --- |
| Day 1 | Dockview workspace, separate WhatsApp, Voice and SMS panels, Meta and Exotel contract fixtures, recipient verification, consent history, unified activity and call continuation. |
| Day 2 | Frappe UI navigation, lead table and pipeline, saved views, counsellor next actions, database-driven manager analytics, reviewed distribution, campaigns and realtime notifications. |
| Day 3 | Explicit demo isolation, manager-only fixture controls, correlated callbacks and reconciliation, private attachment permission repair, diagnostics, scoped SQL aggregation, fictional founder fixtures, validated restore, browser regression checks and handover documentation. |

## Architecture and trust boundaries

Frappe Framework manages authentication, CSRF, document access, files, defaults, notifications and job scheduling. Native Frappe CRM supplies CRM Lead and CRM Call Log, lead assignment, telephony agent lookup and the Desk integration links. The optional Frappe WhatsApp add-on supplies approved native template browsing when installed. Admissions code owns channel identity and consent, campaign snapshots, the outbox, attempts, provider events and the activity projection.

Vue uses Frappe UI components and semantic theme tokens for navigation, forms, menus, tabs, diagnostics, status and errors. Dockview provides panel placement, resizing and restoration. Native file selection remains in use for the CSV preview and validated attachment path. The lead search reuses the permitted Leads view. The profile menu links to the user's Frappe profile.

MariaDB stores durable state and unique intent, attempt and event keys. Redis and Frappe's short worker run operations after commit. The scheduler recovers missed publication and callback jobs. Known delivery, ambiguous timeout, definitive failure and manual reconciliation remain individually represented. The simulated callback parsers implement Meta's signed envelope and Exotel's form-shaped Voice/SMS status fixtures. The extra Exotel fixture token is specific to the mock. Mock origins use reserved `.invalid` HTTPS hosts and the transport stays in process.

The demo flag is checked at intake and dispatch. Independent campaign approval and consent remain mandatory. Application and native lead-file routes enforce current lead access. Manager diagnostics display normalised lifecycle metadata with cancellation actors masked. Reconciliation is audited separately from authenticated fixture receipts.

## Runtime, dependencies and migration

| Area | Verified configuration |
| --- | --- |
| Runtime | Frappe 15.126.0, CRM 1.92.0, Admissions Connect 0.1.0, optional Frappe WhatsApp 1.0.12, MariaDB 10.11 and Redis 7 |
| Frontend | Vue 3.5.47, Vue Router 4.6.5, Frappe UI 1.3.0, Dockview 5.2.0, Socket.IO Client 4.8.3 and Vite 7.3.8 |
| Day 3 dependency | Playwright 1.58.2 for local browser testing |
| Schema | Existing recipient evidence migration retained. Added reconciliation and delayed/throttled outcome values and the repeatable outbox/time provider-event index. Historical rows were preserved. |
| Performance | Lead overview counts moved into SQL. Programme names and provider health use database grouping. The lifecycle lookup plan used a keyed lookup with an estimate of one row after indexing, versus a 77-row estimate before. The main Vite chunk was 716.63 kB minified and 223.54 kB gzip, against 722.62 kB and 228.18 kB at baseline. Application latency and load capacity were outside this measurement. |

## Verification

| Executed check | Result |
| --- | --- |
| `python -m unittest discover -s tests -v` | 15 passed, including provider authentication, payload, response, timeout and reserved-origin contract checks. |
| `docker compose exec -T app bash /workspace/scripts/test-site.sh` | Migration succeeded on the test site. 70 passed, including role boundaries, private files after reassignment, consent, campaign snapshots, worker recovery, diagnostics and the scoped restore. |
| `npm --prefix frontend run build` | Passed. Vite reported the remaining large chunk. |
| `npm --prefix frontend run test:founder` with `UC_E2E_BROWSER_CHANNEL=chrome` | Passed against the running site with separate accounts. Covered navigation, search, role access, assignment, notification, real pane resizing, reload persistence, WhatsApp delivery and reply, brochure sharing, call navigation, recording access, wrap-up, callback creation, SMS delivery, mobile consent, lead switching and campaign creation, approval and delivery. |
| Compose restart, demo seed and confirmed scoped restore | The demo site started and migrated. Repeated seeding retained the named fixtures, and the confirmed restore returned Tara Joshi as New and Unassigned. |

An intermediate run found a MariaDB alias that needed quoting. The site suite passed after that correction. A Chrome invocation exited during launch, and the full browser workflow passed on retry. The native stylesheet parser still prints existing CSS diagnostics during some Frappe tests.

## Boundaries and follow-up

- The restore changes the named founder intake enquiry's stage and assignment. It preserves the rest of the dataset, including prior communications, tasks and campaigns. A complete rewind uses a new demo site.
- The provider lifecycle is demonstrable through fixtures. Live webhook ingress, provider onboarding and Exotel leg-level accounting would require a separate rollout.
- The browser check exercises the primary founder path. Full cross-browser coverage, assistive technology review and concurrent-load stress testing remain open. The callback task is created using the authenticated API in the browser suite, with the manual control covered in the walkthrough.
- Dark mode, WhatsApp Flows, advanced duplicate merging and expanded scheduling remain deferred. The original Frappe accounts and standard manager/counsellor roles are used for local operation.

## Start and demonstrate

Run `docker compose up -d` from the checkout. For first-time setup, follow the [README](../../README.md). Sign in to [Admissions Connect](http://localhost:8000/admissions) using the local demo password. The [founder walkthrough](FOUNDER-DEMO.md) gives the account roles, fictional records, full demonstration sequence and reset command.

The [Day 1 handover](DAY-1.md), [Day 2 handover](DAY-2.md), [Day 3 record](DAY-3.md), [architecture](../ARCHITECTURE.md) and [workspace API](../API.md) cover implementation and development.

## Implementation history

The history starts after baseline `47f3ea3`. Run `git log --reverse --oneline 47f3ea3..HEAD` to include the documentation handover commit.

```text
7724b49 docs: map native Frappe communication capabilities
6f3326e feat: simulate Meta and Exotel provider contracts
9c5b326 feat: add personal dockable admissions workspace
6a0541a feat: add WhatsApp conversation and template review
dc973c7 feat: keep Exotel call console active across navigation
ad04c74 feat: add dedicated Exotel SMS workspace
97a241b feat: separate channel consent from recipient verification
9f214b7 feat: unify and deterministically order applicant activity
2a67108 feat: add WhatsApp media and reactions to simulations
a74325a fix: preserve panel visibility after workspace reset
e092ddf fix: bind communication commands to the selected recipient
8717c10 fix: restore WhatsApp conversation scroll position
b664457 docs: record Day 1 admissions handover and verification
ab83e8d fix: simplify the admissions lead page layout
d06df9f fix: give WhatsApp conversations a single scroll area
8f1284a fix: contain WhatsApp message overflow inside chat
f2f7513 Refine admissions lead detail layout
d9ea46a refactor: modularize admissions frontend navigation
cab0c3f feat: add scoped lead views and admissions pipeline
55ba376 feat: add counsellor next actions and follow-up workspace
c55bc8b feat: add admissions management analytics
3f2439a feat: add scoped Frappe notification records
b56a3c1 feat: add campaign targeting and delivery reporting
c476b1a feat: enforce reviewed lead distribution and reassignment
5ab0e7f feat: integrate realtime admissions notifications and workspace refresh
a908fac docs: record Day 2 admissions verification and handover
967fba4 refactor: unify admissions controls and theme with Frappe UI
40cfa40 fix: tighten admissions lead filters and today layout
8fbbe64 feat: refine admissions lead pipeline board
4c48016 fix: scroll lead pipeline lanes independently
6632596 fix: align admissions lead toolbar spacing
6b258ae feat: add native provider tools to admissions communications
19d11da security: gate simulations and verify provider receipts
9732a13 feat: add Frappe UI integration diagnostics
3b43565 security: scope native lead attachments to current access
e66be5b perf: aggregate scoped lead counts and index provider events
27885e5 feat: exercise delayed and throttled simulated provider outcomes
9f5b0ad feat: seed fictional founder walkthrough and scoped restore
00102cf security: mask cancellation actor in diagnostics
405faa0 style: refine workspace search and profile with Frappe UI
1b7c636 test: exercise founder workflows against the local Frappe site
```
