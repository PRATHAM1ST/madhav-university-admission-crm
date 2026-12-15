# Admissions Connect API

Workspace RPCs are under `/api/method/university_communications.<module>.<method>`. The browser uses Frappe's session cookie and sends the page's `X-Frappe-CSRF-Token` for JSON POST requests. Successful JSON results are in the Frappe `message` envelope. Download methods return binary responses. A missing session, insufficient role or out-of-scope document returns a Frappe authentication or permission error. Missing records and invalid input return Frappe's document and validation errors. Callers should use the HTTP result and display the returned message as text.

See the [versioned OpenAPI contract](api/openapi.json) and [developer guide](developer-guide.md). Managers can open the in-app **Developer reference**.

## Leads and workspace

| Methods | Main parameters and results | Access |
| --- | --- | --- |
| GET `api.bootstrap`, `api.approved_templates`, `api.overview` | Identity, permission flags, site mode and timezone, allowed selections, and permitted lead counts | Staff |
| GET `api.list_leads`, `lead_workspace.list_view`, `lead_workspace.recent_leads` | Search and allowlisted filters, offset, or known lead IDs. Return scoped rows and pagination metadata | Staff. Intake view requires a manager |
| GET `api.lead_detail` | `name`. Returns the lead, current channel policies, recent communication summaries, notes and tasks | Lead read |
| GET `search.results` | `query`, optional `entity`, `offset`, `limit` and `activity`. Returns ranked CRM and admissions records plus matching activity. Matches use two characters for records and three for activity | Staff, with record, parent activity and category permissions |
| GET `search.palette` | Optional JSON array of recent lead IDs. Returns readable recent leads, upcoming work, personal saved views and CRM command permissions | Current staff user |
| POST `api.create_lead`, `api.update_lead`, `lead_workspace.save_profile` | Intake identity and applicant details, or a lead ID with allowlisted fields. Creation returns the lead ID, whether it already existed and potential match count for new records | Staff to create, lead write to edit. Changing owner requires a manager |
| POST `lead_workspace.move`, `lead_workspace.bulk_move` | Lead ID and optional prior stage, or a map of IDs to prior stages. Include a reason for closing as Not interested | Lead write. Stale stage returns a validation error |
| GET `lead_workspace.duplicates`, POST `lead_workspace.record_duplicate_review` | Lead ID, optional second lead ID and review disposition. Records a decision | Lead read to view, manager to record a decision |
| GET `lead_workspace.saved_views`, POST `lead_workspace.save_view`, `lead_workspace.delete_view` | A label, allowed filters, columns and view mode. Return personal saved views | Staff |
| GET `lead_workspace.export_csv`, POST `lead_workspace.import_csv` | Export filter options, or CSV text with an explicit import confirmation after preview | Manager. Export also checks native export permission |
| GET `api.team_members`, `assignments.intake_team`, POST `assignments.preview`, `assignments.distribute` | Selected lead IDs and strategy, optional owner or designation, and `preview_hash` on confirmation | Manager |
| GET `workspace.load_layout`, POST `workspace.save_layout` | Permitted Dockview panel IDs and geometry. Return the layout or a save confirmation | Current staff user |

## Communications

| Methods | Main parameters and results | Access |
| --- | --- | --- |
| POST `api.send_message` | `lead`, `channel`, `idempotency_key`, `operation` and the applicable template, reply text or call options. `expected_endpoint` rejects a recipient change. For SMS, the optional `preview_key` binds the command to the server-rendered body and template revision. Returns the intent ID and state | Lead write and current channel eligibility |
| POST `api.cancel_intent` | Intent `name`. Cancels an eligible queued request | Lead write |
| GET `whatsapp.conversation`, POST `whatsapp.mark_read` | `lead`, optional `before` and `query`, or inbound message ID for the read marker. Returns message rows and cursor | Lead read |
| GET `whatsapp.inbox` | Optional applicant or programme `query` and `offset`. Returns the latest visible activity per enquiry and channel, plus unread flags | Staff with lead read |
| POST `whatsapp_media.attach`, GET `whatsapp_media.download` | `lead`, filename and base64 content up to 3 MB, or an intent ID for download. Upload returns the private File ID and validated metadata | Lead write and reply eligibility for upload. Lead read for download |
| GET `sms.preview`, `sms.history`, POST `sms.retry` | Lead and approved template, lead and requested history count, or failed intent ID. Returns preview, delivery rows or a new intent | Lead access. Retry repeats validated template and recipient checks |
| GET `calls.history`, `calls.active_call`, `calls.status`, `calls.recording` | Lead, current agent, intent ID or call-log ID. Returns agent or scoped call state, history or WAV content | Staff and applicable lead access |
| GET `calls.call_center` | Current agent's active calls and wrap-up records, with scoped queue summaries | Staff. Unlinked calls expose assigned records only and mask caller numbers |
| POST `calls.end`, `calls.inbound_action`, `calls.wrap_up` | Intent or call-log ID, call action, disposition, notes, next action, stage and optional follow-up. The assigned intake agent can wrap an unlinked call | Lead write for linked calls. Inbound controls require the assigned agent |
| POST `calls.abandon_waiting` | Call-log ID for a waiting inbound simulation | Manager in simulation mode |
| GET `calls.draft`, POST `calls.save_draft`, `calls.link_intake` | Call-log ID, or call draft fields with a revision, or destination enquiry with identity confirmation evidence | Assigned agent. Linking also checks target lead write and simulation mode |
| GET `activity.timeline`, `api.communication_log` | Lead with filters and a stable `before` cursor, or grouped channel history | Staff and applicable lead read |
| GET `consent.history`, POST `consent.verify_recipient`, `api.record_consent`, `consent.correct_recipient` | Lead, channel, selected endpoint, evidence and new phone when correcting. Returns scoped evidence or the revised endpoint identity | Lead access. Correction requires a manager |
| GET `whatsapp.templates_for_review`, POST `whatsapp.review_template`, GET `native.whatsapp_templates` | Template revision and supported review decision, or optional search and offset for native approved templates | Manager for simulated review. Native template list requires the upstream permission |

Queueing can fail on invalid recipient evidence, revoked consent, a closed reply window, a changed template, an active voice call or a paused provider. Dispatch suppresses work when a mock origin fails validation. Duplicate requests keep their original intent when the key and payload match. A confirmed rejection and an uncertain timeout have separate states. The scheduler retries publication and callbacks where appropriate. Uncertain sends require reconciliation.

## Follow-ups, reporting and settings

| Methods | Main parameters and results | Access |
| --- | --- | --- |
| GET `productivity.dashboard`, `productivity.task`, `productivity.lead_tasks` | Task offset, task ID, or lead ID. Returns next actions and scoped ToDos | Staff and applicable lead and task access |
| POST `productivity.create_task`, `productivity.reschedule_task`, `productivity.finish_task`, `productivity.add_counselling_note` | Lead or task ID, local due time and optional task details or a counselling note. Returns native task or note identity | Lead and task write |
| GET `knowledge.library`, `knowledge.notes`, POST `knowledge.share`, `knowledge.save_note`, `knowledge.set_interest` | Search and programme filters, personal notes, lead and catalogue choice, or current published resource revision and idempotency key | Staff and applicable lead access. Shares obey WhatsApp policy |
| POST `knowledge.save_programme`, `knowledge.save_resource` | Catalogue fields and publication state or approved share text and URL | Manager |
| GET `analytics.dashboard`, `analytics.drilldown` | Inclusive date range, filters, and metric/value/offset for drilldown | Manager, using Frappe's lead visibility filter |
| GET `performance.report`, `performance.reviews`, POST `performance.save_review`, `performance.resolve_flag` | Period, user, review details or flag ID | Counsellors see their own report and published reviews. Manager for team access and review changes |
| GET `notifications.inbox`, POST `notifications.mark_read` | Optional notification ID. List includes unread count and permitted linked records | Current staff user |
| GET `campaigns.list_campaigns`, `audience_options`, `get_campaign` within `campaigns` | Campaign ID for its details, preview, outcomes and history | Manager |
| POST `campaigns.save_campaign`, `preview_campaign`, `request_approval`, `approve_campaign`, `reject_campaign`, `dispatch_campaign`, `stop_campaign` within `campaigns` | Template, purpose, audience filters or fixed lead IDs and optional schedule. Review commands carry the preview's snapshot hash | Manager. Approval must come from a different person from the creator and preparer |
| GET `diagnostics.health`, `diagnostics.requests`, `diagnostics.lifecycle` | Provider and worker health, request offset and issue filter, or intent ID. Lifecycle returns normalized attempt and callback metadata | Manager. Per-lead rows also check native lead visibility |
| POST `api.set_provider_enabled`, `api.simulate_incoming`, `api.simulate_receipt`, `calls.simulate_inbound` | Account ID and enable flag, verified lead and fictional reply, intent and allowed result, or fictional caller and scenario | Manager. Provider event simulation requires demo mode |

Reporting timestamps use the Frappe site timezone. The local Compose setup uses Asia/Kolkata. The provider API surface is limited to these authenticated fixture controls. Meta and Exotel callback contracts run inside the closed simulator.
