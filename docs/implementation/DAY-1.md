# Day 1 · Admissions communication workspace

## Implementation checklist

- [x] Audit the installed stack, existing data flow, permissions and tests.
- [x] Add provider contracts and verify the mock-only boundary.
- [x] Add a per-user Dockview workspace and narrow-screen tabs.
- [x] Build independent WhatsApp, Exotel voice and SMS experiences.
- [x] Place recipient verification and consent history in each channel.
- [x] Add a unified, deterministic applicant activity timeline.
- [x] Verify the mounted Docker site, frontend, provider fixtures and core browser workflows.

## Baseline

The local Docker site uses Frappe Framework **15.126.0**, Frappe CRM **1.92.0** (commit `638bf3db23e7142870819a213368e028866b79b1`), and Admissions Connect **0.1.0**. No WhatsApp app is installed. The work started with a clean `main` at `47f3ea3`. The active Docker service mounts this checkout, so the Day 1 branch uses the same checkout and development volumes. The test script uses `test-admissions.localhost`.

The existing site responded on port 8000. The baseline frontend compiled with Node 24.15.0 and npm 11.12.1. The 10 host Python tests and 25 site integration tests passed. Vite reported its existing large-chunk warning.

## Native capability mapping

| Area | Available on the pinned stack | Day 1 decision |
| --- | --- | --- |
| Admissions records | CRM Lead, CRM Deal, Contact and CRM Organization | Keep CRM Lead and its admissions custom fields as the applicant record. Keep native contact and deal workflows accessible in CRM. Admissions stages and assignments remain on the existing lead. |
| Voice records | CRM Call Log, CRM Exotel Settings, CRM Telephony Agent, CRM Telephony Phone and the native Exotel modal | Reuse CRM Call Log and the agent device lookup. The native Exotel handler makes requests directly, independently creates call logs and links by phone number. Use its Voice v1 contract with an admissions outbox adapter and the verified applicant link. |
| WhatsApp | CRM activities/composables and methods in `crm.api.whatsapp`, gated on WhatsApp Settings and an active WhatsApp Account | The pinned CRM expects the separate `frappe_whatsapp` app and its WhatsApp Message records. Its document controller submits outbound requests on update. Use a Meta-compatible mock with the existing message intents and inbound event records. An optional native migration needs a pinned add-on and a proven way to preserve policy on all outbound paths. |
| SMS | Framework SMS Settings with a generic gateway abstraction | Keep channel-specific consent, approved revisions and DLT mapping. Use the documented Exotel SMS v1 adapter. |
| Activities | Native Comment, ToDo, CRM activity and notification APIs | Reuse Comment and ToDo. Combine those records with admissions consent, audit, campaign and communication records for the applicant timeline. |
| Assignment | CRM assignment settings, framework assignment rules and document permissions | Keep the existing admissions-specific owner and confirmed distribution logic, including reassignment audit and follow-up transfer. |
| Views | Native CRM View Settings and list filters | Keep the existing CRM list views. Dock layout preferences belong to the current user and contain only workspace geometry and static panel IDs. |
| Realtime and async | Socket.IO, `publish_realtime`, workers and scheduler | Keep the Frappe queue and scheduler recovery. The workspace can refresh authenticated call and delivery state from the same records. |
| Reliability | Frappe transactions, role permissions and document hooks | Keep UC Endpoint, Consent Event, Suppression, Outbox, Dispatch Attempt and Provider Event as the policy and dispatch records. Keep UC Recording Asset as private recording metadata and UC Campaign/Recipient as campaign controls. |

## Delivered

- Dockview is specific to WhatsApp, Calling and SMS. Desktop layouts support split resizing, tab groups, drag-and-drop, collapse and reopening, maximize and restore, and tabbed or side-by-side presets. Narrow screens use three channel tabs. Applicant details, Activity, Notes, Follow-ups and Reference library are sections on the lead page. The communications-only arrangement uses a new Frappe user default and starts in the tabbed layout. Drafts stay in memory across navigation, panel changes and minimizing the call console.
- WhatsApp has chronological conversations, unread counts, message search, older pages, quoted replies, copy, reactions, quick replies, private image and audio/video preview, and document downloads. Approved templates fill applicant and programme variables. The 24-hour reply window is enforced both at queue time and dispatch. Managers edit revisions in Frappe and use simulated submission, approval and rejection in the workspace.
- Calling uses native CRM Call Log records and CRM Telephony Agent device lookup. Call state survives page navigation and refresh. One agent can have one active call or uncertain outbound attempt. Incoming scenarios include a known applicant, missed call, unavailable counsellor, shared number and admissions desk routing. Wrap-up records an outcome, optional next action, stage and callback in the native lead, Comment and ToDo records. Playback stays behind the authenticated recording endpoint.
- SMS uses its own preview and history with the verified recipient, approved template and variables, GSM-7 or Unicode units, estimated segments and simulated cost, sender ID, DLT template and entity. Retry is available after confirmed provider rejection of the original attempt, with the same recipient and template revision.
- Each channel displays consent, verification, recipient, recorded basis and history. Managers can correct endpoints. The corrected number requires independent verification and fresh consent. Existing conversations and call records remain accessible. Revocation suppresses queued work and rejects new direct API sends.
- The unified timeline uses server-side descending timestamps and a stable secondary key. Filters cover type, actor and dates. Call wrap-up comments and native call records appear once where they correspond to the same interaction. Campaign details are manager-scoped. Provider events show normalized statuses.

## Contracts and configuration

The adapters simulate provider request paths, body encoding, fictional authentication, acceptance and provider IDs. Meta status and inbound message fixtures use an HMAC over the JSON body. Exotel status fixtures use the simulated callback token and validate the SID and correlation field against the original request. Acceptance, delivery and read state remain separate. Tests cover rejection, throttling, ambiguous timeout, event deduplication and non-regression on late receipts.

Optional site configuration `uc_mock_endpoints` is a mapping from `Voice`, `SMS` and `WhatsApp` to reserved HTTPS `.invalid` origins. The in-process router has no network client. Dispatch suppresses intents if an external origin is configured. The direct native Exotel send and callback methods and the pinned CRM's outbound WhatsApp methods are blocked on the demo site so they cannot bypass the managed workflow.

Existing native lead creation and assignment, comments, follow-up tasks, call logs, notifications and reference sharing remain available. The existing app owns endpoint policy, template revisions, event deduplication, outbox attempts, campaign review and private recording metadata. The optional Frappe WhatsApp add-on and separate Exotel WhatsApp adapter are outside this stack.

## Dependency, schema and API changes

- Added `dockview-vue@5.2.0` and its locked `dockview-core` dependency. Frappe, CRM, Frappe UI and backend dependency versions are unchanged.
- Extended UC Endpoint with verification evidence, actor, timestamp and the Superseded state. Extended UC Consent Event with consent source, UC Provider Event with the provider object ID, and UC Template with category, text header/footer, quick replies and provider review fields.
- The recipient evidence migration preserves seeded fictional verification and marks pre-existing endpoints without evidence for review. Existing consent and communications stay linked to the original endpoint. New lead intake creates pending channel endpoints.
- Added authenticated routes in `workspace`, `whatsapp`, `whatsapp_media`, `sms`, `consent`, `calls` and `activity`. Existing command names remain in use. `send_message` accepts optional quoted-message, reaction and attachment identifiers for WhatsApp replies. The lead detail response includes channel consent and verification summaries.

## Verification and limitations

- On 11 December 2026, `python -m unittest discover -s tests -v` passed 14 tests and `docker compose exec app bash /workspace/scripts/test-site.sh` passed 33 tests. The suites cover lead access, consent, order, queue recovery, idempotency, template review, call recovery, inbound routing, recordings, private WhatsApp media, SMS rejection retry and provider contracts.
- Playwright exercised desktop drag-and-drop, resizing, collapse/reopen, reset, layout restoration and maximize/restore. It also checked lead navigation with a preserved WhatsApp draft, latest-message scroll position, WhatsApp text and image delivery, authenticated image retrieval, SMS DLT and sizing preview through confirmed delivery, activity filtering, a connected call across navigation and refresh, native call wrap-up and recording readiness, and direct native Exotel blocking. After the layout revision, desktop, tablet and mobile checks confirmed the three communication tabs and the separate lead sections.
- The frontend build completes. Vite reports a large JavaScript chunk. The current application is a fictional demo with no live provider ingress, outbound networking or provider billing.
- The Exotel v1 simulator uses aggregate initiated, ringing, connected and terminal states. Separate agent/applicant leg timelines and reconciliation against Exotel Call Details remain open. Configuring a live calling account would require separate verification and rollout.
- WhatsApp supports private media on replies, text template headers/footers and template quick-reply buttons. Media template headers, standalone interactive lists, inbound media fixtures, native WhatsApp document migration and WhatsApp Flows are open. [Meta WhatsApp Flows](https://developers.facebook.com/documentation/business-messaging/whatsapp/flows/)
- Drafts are intentionally session-scoped. Active calls and layouts can be restored after refresh. Historic inbound WhatsApp records without a Meta message identifier remain readable and cannot be quoted or reacted to through the provider.

## Milestone commits

| Commit | Message |
| --- | --- |
| `7724b49` | docs: map native Frappe communication capabilities |
| `6f3326e` | feat: simulate Meta and Exotel provider contracts |
| `9c5b326` | feat: add personal dockable admissions workspace |
| `6a0541a` | feat: add WhatsApp conversation and template review |
| `dc973c7` | feat: keep Exotel call console active across navigation |
| `ad04c74` | feat: add dedicated Exotel SMS workspace |
| `97a241b` | feat: separate channel consent from recipient verification |
| `9f214b7` | feat: unify and deterministically order applicant activity |
| `2a67108` | feat: add WhatsApp media and reactions to simulations |
| `a74325a` | fix: preserve panel visibility after workspace reset |
| `e092ddf` | fix: bind communication commands to the selected recipient |
| `8717c10` | fix: restore WhatsApp conversation scroll position |

## Start Day 2

Use the current branch, `codex/day-1-admissions-workspace`, and the [local setup guide](../../README.md). On the existing Windows Docker checkout run:

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
docker compose restart app
docker compose exec app bench version
python -m unittest discover -s tests -v
docker compose exec app bash /workspace/scripts/test-site.sh
```

Wait for the app log to show port 8000. Sign in to [Admissions Connect](http://localhost:8000/admissions) as a demo counsellor and open a fictional applicant. Use a demo manager account for template review, recipient correction and incoming routing. Review the remaining provider limitations above before deciding which ones Day 2 needs.

## References

- [Frappe CRM Exotel integration](https://docs.frappe.io/crm/exotel) and [pinned Exotel handler](https://github.com/frappe/crm/blob/638bf3db23e7142870819a213368e028866b79b1/crm/integrations/exotel/handler.py)
- [Frappe CRM WhatsApp integration](https://docs.frappe.io/crm/whatsapp), [pinned CRM WhatsApp API](https://github.com/frappe/crm/blob/638bf3db23e7142870819a213368e028866b79b1/crm/api/whatsapp.py) and [Frappe WhatsApp document controller](https://github.com/shridarpatil/frappe_whatsapp/blob/master/frappe_whatsapp/frappe_whatsapp/doctype/whatsapp_message/whatsapp_message.py)
- [Exotel Voice v1](https://developer.exotel.com/docs/voice-v1/api-reference/connect-two-numbers), [Exotel SMS](https://developer.exotel.com/docs/sms-api/api-reference/send-sms), [Meta Cloud API](https://developers.facebook.com/documentation/business-messaging/whatsapp/about-the-platform/) and [Dockview](https://dockview.dev/)
