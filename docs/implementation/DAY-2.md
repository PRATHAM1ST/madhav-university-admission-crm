# Day 2 · Admissions Connect

Day 2 extends the existing fictional communication workspace into the daily lead, follow-up, management and campaign workflows. Work continues on `codex/day-1-admissions-workspace` from `f2f7513`. The starting worktree was clean.

## Implementation checklist

- [x] Read the Day 1 handover and review the commits and dependency changes after `47f3ea3`.
- [x] Run host tests, site integration tests and the production build as a baseline.
- [x] Modularize navigation and request state while preserving the call console, Dockview and drafts.
- [x] Add scoped lead views, controls and pipeline transitions on native CRM Lead.
- [x] Add a personal counsellor queue, tasks and reference access.
- [x] Add manager admissions and operations analytics with historical attribution.
- [x] Extend assignment preview and reassignment verification.
- [x] Extend campaign targeting, approval and delivery reporting.
- [x] Add personal notifications, scoped realtime refresh and a polling fallback.
- [x] Run acceptance tests and build, inspect both roles in the browser, and record the handover.

## Baseline

- `python -m unittest discover -s tests -q` passed 14 tests.
- `docker compose exec -T app bash /workspace/scripts/test-site.sh` passed 33 tests after migration.
- `npm.cmd --prefix frontend run build` succeeded with the existing large-chunk warning.
- Day 1 added Dockview and preserved Frappe authentication, native CRM Lead, ToDo and CRM Call Log. All communication remains on the simulated outbox and consent path. The lead list and campaign and performance modules already exist, so Day 2 extends those entry points.

## Delivered

- Vue Router handles lead, task and campaign URLs under `/admissions#/`. The notification panel and active-call console stay in the application shell. Lead, campaign and analytics bundles load on demand. Page requests are cancellable. Lead views provide skeletons, scoped empty states, keyboard search with `/`, and accessible selectors for moving cards. The browser warns when leaving with a communication draft. Changed campaign forms also prompt before navigation.
- The lead table and pipeline use native CRM Leads. Views, counts, sorting, filters and saved columns use the same scoped listing endpoint. Managers can preview fictional CSV imports, export filtered rows with native export permission, distribute selected leads and confirm bulk stage changes. A stage change checks the prior stage when supplied, validates a structured reason for newly lost enquiries and records an audit event. Applicant metadata includes a parent or guardian contact, last actual contact, documents, intake and derived application status.
- Today includes a deterministic Next Action queue and personal sections for follow-ups, replies, calls, callbacks, appointments, priority leads, recent leads and performance. The queue orders overdue callbacks first, then unread replies, high-priority uncontacted leads, other overdue tasks, today's follow-ups, application deadlines, missing documents, unresolved missed calls and routine follow-ups. Task priority, relevant timestamps and stable IDs break ties. Native ToDos support creation, rescheduling, priority, completion outcome and record deep links. The reference library is available from the lead and as an optional Dockview tab. It supports fictional programme resources, reusable WhatsApp replies and structured notes.
- Management analytics includes a date-filtered admissions cohort, conversion funnel, enquiry trends, programme and source breakdowns, stage distribution, workload, follow-up ageing, communication activity and campaign performance. Cards and charts open filtered records. Programme, intake, source and counsellor filters work on demo data. Campus and team appear when populated.
- Distribution supports balance by active workload, persisted round-robin rotation, programme specialization, designation and manager-selected owners. Previews include exclusions, current and projected workload and proposed moves. Confirmation checks the underlying lead versions and workload in a transaction. The CRM Lead controller remains the owner of the assignment. Open follow-ups transfer, completed activity keeps its attribution, and the new owner receives a notification.
- Campaigns support SMS and WhatsApp drafts, audience targeting, personalized previews, simulated cost, independent approval and rejection, and scheduling. Approval records a recipient and template snapshot. Dispatch revalidates the snapshot, consent, suppression and recipient identity. Campaign pages show per-channel progress and outcomes, including exclusions and unknowns. Cancel applies to unsent work.
- The notification bell uses Frappe Notification Log. It includes new assignments, incoming messages and calls, misses, reminders, overdue tasks, campaign review and completion, communication failures and important recipient or consent changes. Realtime sends only a refresh scope to authenticated user rooms. Lead, task and campaign details are read through the normal permission-checked endpoints. Reconnection and tab visibility refresh from the database, with a 15-second polling fallback when disconnected.

## Native records and permissions

- CRM Lead remains the applicant record. Native Contact and Deal stay available in Frappe CRM for general CRM workflows. The admissions journey is tracked on the lead and its stage timeline. Native lead status, comments, ToDos, CRM Call Log, Frappe authentication, scheduled jobs and Redis-backed Socket.IO are reused.
- The pinned CRM's native saved views use CRM filter and route settings. Admissions views use Frappe user defaults so they can retain computed views and admissions columns. The workspace uses Vue component state for application state, with session-scoped communication drafts and recent lead IDs. The pinned Frappe UI resources support abortable reads. The existing small request client was kept to preserve Frappe CSRF, JSON command and error behavior. [Frappe CRM saved views](https://docs.frappe.io/crm/view)
- Ownership remains on `CRM Lead.lead_owner`. The current lead rule also applies to assignments' follow-ups and notification links. Counsellors can create, reschedule or complete their own authorized follow-ups. Native assignment operations are restricted to the CRM Lead ownership path. Frappe Assignment Rules remain available for other DocTypes. The local sites were checked for an enabled CRM Lead rule and had none. [Frappe CRM assignment rules](https://docs.frappe.io/crm/assignment-rule)
- Campaign, distribution and management endpoints require a manager. CSV export also checks Frappe's native permission. In-app notices use generic titles and the native record without generating notification mail. All transport calls continue through the Day 1 simulator.

## Migrations, dependencies and API

- `bench migrate` adds admissions profile fields and the Application Submitted stage on CRM Lead, task kind and completion outcome on ToDo, and availability and programme specializations on User. It adds assignment and notification lookup indexes. Existing stages and attribution records are preserved. The optional reference tab uses the existing per-user layout field.
- UC Campaign and UC Campaign Recipient add audience filters, purpose, scheduling, review, approval snapshots, delivery bookkeeping and execution reasons. Day 1 campaigns awaiting dispatch need a new preview and review. Previously queued delivery records remain readable.
- The frontend adds `socket.io-client@4.8.3` and uses the existing Vue Router and Dockview dependencies. Vite emits a manifest and a hashed application entry. The local Compose app serves Frappe Socket.IO on loopback port 9000 by default, configurable with `UC_REALTIME_PORT`. A reverse-proxied installation can serve the native socket endpoint on the app origin. The Frappe version remains 15.126.0 and Frappe CRM remains 1.92.0. [Frappe realtime](https://docs.frappe.io/framework/user/en/api/realtime)
- New web API methods live in `lead_workspace` for view state, stage moves, applicant details, duplicate review and CSV transfer. `productivity` provides dashboard, lead tasks, task details and task commands. `analytics.dashboard` and `analytics.drilldown` are manager-only. `notifications.inbox` and `notifications.mark_read` operate on the current user's accessible notices. `campaigns` adds audience options, details, review request and rejection. Existing lead, consent, provider and assignment entry points continue to serve the workspace.

## Metric definitions

| Measure | Calculation |
| --- | --- |
| Admissions cohort and conversion | Distinct accessible leads created within the selected site-local dates. Stage and assignment are reconstructed as of the end of the period from audited changes. Confirmed admissions divided by cohort size gives conversion. Funnel steps count verified progression. Application Submitted is the explicit submission milestone. |
| Counsellor attribution | The original task completion actor, message requester, call agent and stage or assignment event are retained. Reassignment changes current workload only. |
| Workload and follow-ups | Workload is current active enquiries per counsellor. Overdue is open work past due. Compliance divides on-time completions by elapsed tasks with a recorded or still-open outcome. Ageing uses the current task due time. |
| First response and calls | First outbound dispatch or call after lead creation, based on recorded attempts and native call times. Call duration and connected or missed counts come from native call logs. |
| Delivery and replies | WhatsApp and SMS are separate. Delivery rates use known attempted delivery outcomes. WhatsApp response uses distinct replies after a confirmed delivery. Unknown outcomes remain visible. Duplicate provider receipts are collapsed. |
| Campaign performance | Per-campaign recipients and intent outcomes, with explicit excluded, queued, accepted, sent, delivered, read, failed and unknown states where applicable. |

An empty or unknown denominator displays an unavailable rate. The manager dashboard lists the metric definitions alongside the reports.

## Verification

- Host Python suite passed **14 tests**. The disposable Frappe site suite passed **61 tests** after migration. The combined run includes Day 1 transport and consent, lead scope and CSV, stage history, native task ownership, assignment preview and transfers, historical metrics, maker-checker, expired and changed campaign inputs, and notification scope and deduplication.
- The first integrated run exposed a compatibility regression in the existing `complete_task` endpoint when given a native assignment. It again rejects the assignment as the wrong task type. Browser verification also exposed a duplicate Vue mount when a lazy page imported the unversioned entry URL. The Vite manifest now gives the page and its imports a single hashed entry.
- The production build passed. Vite still reports a chunk larger than 500 kB. Splitting the lead, analytics and campaign pages reduced the main JavaScript entry from 899 kB at the Day 1 baseline to about 716 kB.
- Playwright verified the counsellor's scoped table, search, private saved views, pipeline drag-and-drop, lead and task URLs, task completion, personal queue, performance and reference access. It checked the manager's analytics drill-down, campaign deep links, distribution preview and confirmation, and the previous owner's open lead tab losing access. A second manager approved a fictional campaign and its delivery report reached Delivered.
- The browser received an incoming WhatsApp update over an authenticated Socket.IO connection, opened its notification, retained a WhatsApp draft through navigation, restored an active call after reload and ended it with synthetic recording available. The mobile layout kept the three communication tabs within a 390 px viewport.
- The theme follow-up standardized visible controls, calendars, menus, progress and Lucide icons on Frappe UI. Tables, charts and Dockview use the same Frappe surface, ink and outline tokens. The production build, both browser roles and all 78 referenced icon styles were verified after the change.

## Remaining scope and Day 3

- A channel has one active verified recipient per lead. To use the parent or guardian's number, a manager can establish a new recipient revision on that channel and record its verification and consent. The lead profile retains the applicant and alternate contact details.
- The lead table uses pages of up to 50 records. Pipeline stages load their own batches as you scroll, and the board fills the desktop workspace. Private views are specific to Admissions Connect. Duplicate review records a disposition in the lead audit. Merging remains optional.
- CSV imports allow at most 100 records per file. Exports allow up to 5,000 rows and include operational lead fields. Campaign targeting considers up to 1,000 candidates and a preview contains up to 200 recipients. Unsent campaign work can be cancelled. Pause and call campaigns remain optional.
- Some older records lack audited stage history or a dispatch timestamp. Reports use the available recorded state or request timestamp for those records. Historical ownership and communication outcomes should be spot-checked during Day 3.
- From this checkout, run `npm.cmd --prefix frontend run build` and `docker compose up -d app`. Wait for port 8000 to respond. Use the demo manager and counsellor accounts from the local setup guide. Review a campaign with a second authorized manager. Run host and site verification again after any migrations.
- Day 3 should review large-cohort and campaign query plans, task and permission edge cases, reconnect behavior, and demo presentation. [Local setup guide](../../README.md)

## Milestone commits

| Commit | Message |
| --- | --- |
| `d9ea46a` | refactor: modularize admissions frontend navigation |
| `cab0c3f` | feat: add scoped lead views and admissions pipeline |
| `55ba376` | feat: add counsellor next actions and follow-up workspace |
| `c55bc8b` | feat: add admissions management analytics |
| `3f2439a` | feat: add scoped Frappe notification records |
| `b56a3c1` | feat: add campaign targeting and delivery reporting |
| `c476b1a` | feat: enforce reviewed lead distribution and reassignment |
| `5ab0e7f` | feat: integrate realtime admissions notifications and workspace refresh |
