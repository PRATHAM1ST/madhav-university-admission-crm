# Day 3 · Founder demo hardening

## Prioritized implementation checklist

- [x] Review the Day 1 and Day 2 handovers and commits, the installed dependency versions, the recipient-evidence migration, and the working tree.
- [x] Start from the existing local Compose site and establish the Python, Frappe, and production-build baseline.
- [x] Harden simulation isolation and scoped communication access before adding controls.
- [x] Add manager diagnostics to the existing provider workspace, using Frappe UI components and theme.
- [x] Check database and frontend query costs against the existing paths before changing them.
- [x] Seed and document a repeatable fictional founder workflow.
- [x] Verify the application against real HTTP responses and record the final results, limitations, and commit history.

The branch was clean at `6b258ae`. The local stack is Frappe 15.126.0, CRM 1.92.0, optional Frappe WhatsApp 1.0.12, Frappe UI 1.3.0, Dockview 5.2.0, and Socket.IO Client 4.8.3. The baseline passed 14 host tests and 64 site tests. The frontend build passed with Vite's existing large-chunk warning. The site test produced CSS parser diagnostics from a native asset and exited successfully.

## Hardening and diagnostics

- Simulation requires the explicit site flag at intake and dispatch. Native CRM authentication and permissions still govern the workspace. Technical replies, manual callbacks and reconciliation require a manager. Receipts validate the fixture envelope, provider ID and correlation. WhatsApp also validates the recipient. Manual resolution of an ambiguous submission records an audited reconciliation event.
- Native private CRM Lead File downloads now check the same lead boundary as the app. The regression suite checks the former owner after reassignment. Browser checks also exercised permitted and denied recording downloads.
- The existing provider route now reports the actual short queue, the most recent outbox sweep, request states, dispatch attempts, callbacks and reconciliation. Managers can exercise successful, rejected, delayed, throttled and unknown outcomes. Delayed scenarios retain the accepted state until the manager sends a correlated callback.

## Performance and frontend

- Lead counts aggregate in MariaDB using a shared Frappe permission predicate. Bootstrap groups programme names at the database. The manager provider page also uses grouped counts.
- Added `UC Provider Event(outbox, occurred_at)` through the existing idempotent migrate hook. On the local demo database, `EXPLAIN` for the per-request status lookup moved from a full scan with an estimate of 77 examined rows to a keyed `ref` lookup with an estimate of one. Load testing remains open.
- Vite emitted a 722.62 kB primary JavaScript chunk at baseline and 716.63 kB after the on-demand performance, call, reference and diagnostics changes. Gzip output moved from 228.18 kB to 223.54 kB. The frontend build still reports the 500 kB chunk threshold.
- The manager diagnostics, profile menu, enquiry search and mobile channel picker use Frappe UI. Dockview supplies the desktop panel engine and uses the Frappe theme tokens. The two file pickers use Frappe buttons and native chooser inputs for local CSV preview and the existing validated WhatsApp upload flow.

## Data and verification

- The seeder provides 16 named enquiries, two intakes, four demo staff accounts and a programme brochure for the walkthrough. Ojas has five persisted outbound intents spanning delivered, failed, unknown and completed outcomes, with incoming reply and call examples. The scoped restore returns Tara to New and Unassigned and preserves history. The confirmed command was exercised on the intended Compose site.
- A candidate integration run exposed MariaDB's reserved `HIGH_PRIORITY` identifier in the aggregate query. The alias was quoted and the suite reran successfully. The Frappe test launcher now detects failed or empty unittest results even when Bench exits zero.
- The provider host suite, Frappe site suite, production frontend build, seeded demo checks, migration and live Playwright workflow are recorded in the [final report](FINAL-REPORT.md).

## Scope at handover

The local demo simulates provider contracts without network calls. Live provider ingress, live telephony, production deployment, expanded accessibility and concurrency stress coverage remain future work. The restore acts on the named intake scenario. A full historical dataset rewind would require a fresh demo site and volumes. See the [founder walkthrough](FOUNDER-DEMO.md) for the account and rehearsal steps.

## Day 3 implementation commits

| Commit | Milestone |
| --- | --- |
| `19d11da` | Gate simulations and verify provider receipts |
| `9732a13` | Add Frappe UI integration diagnostics |
| `3b43565` | Scope native lead attachments to current access |
| `e66be5b` | Aggregate scoped lead counts and index provider events |
| `27885e5` | Exercise delayed and throttled simulated outcomes |
| `9f5b0ad` | Seed the founder walkthrough and scoped restore |
| `00102cf` | Mask cancellation actors in diagnostics |
| `405faa0` | Refine workspace search and profile with Frappe UI |
| `1b7c636` | Exercise founder workflows against the local Frappe site |
