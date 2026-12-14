# Admissions Connect architecture

The app ships a development CRM for admissions counsellors. Its `/admissions` workspace uses Vue and the official Frappe UI design system. The authenticated route serves the Vue assets and an anti-CSRF token. Native CRM Lead, CRM Call Log, Comment and ToDo hold applicant activity. Admissions fields extend the native documents. The unmodified Frappe CRM workspace is available at `/crm`.

The two blueprint PDFs and companion data dictionary informed the model and operating flows. The `UC` DocTypes cover provider configuration, consent, dispatch, reference resources, campaign approval and audit. Counsellors see assigned leads. Managers use their native Frappe permission scope. Shared telephone numbers can represent distinct applicants.

```mermaid
flowchart LR
    Login["Frappe login"] --> Session["Session cookie and CSRF token"]
    Session --> UI["Vue workspace · Frappe UI · Dockview"]
    UI --> RPC["Frappe RPC and document permission checks"]
    RPC --> Lead["CRM Lead · owner and admissions stage"]
    Lead --> Native["Comment · ToDo · CRM Call Log · private File"]
    RPC --> SQL[("MariaDB · policy, outbox and audit")]
    SQL --> Queue["Redis · short worker and scheduled recovery"]
    Queue --> Mock["In-process Meta and Exotel fixtures"]
    Mock --> SQL
    SQL --> Notify["Frappe Notification Log and Socket.IO"]
    Notify --> UI
```

| Record | Responsibility |
| --- | --- |
| CRM Lead | Canonical applicant, stage and owner. Assignment updates the active native ToDos and records an audit event. |
| CRM Call Log, Comment and ToDo | Canonical call history, counselling note and follow-up. A simulated outgoing call links its CRM log from the outbox. |
| UC Endpoint, Consent Event and Suppression | Verified recipient identity, historical evidence and current channel opt-out. |
| UC Outbox, Dispatch Attempt and Provider Event | Communication request and state projection, committed attempts, deduplicated callbacks and separately identified manager reconciliation. |
| UC Recording Asset and native private File | Recording availability and authorised attachments. Current lead access governs the app endpoints and native private lead downloads. |
| UC Campaign and Campaign Recipient | Authoring, independent review, frozen recipient eligibility and per-recipient delivery links. |
| UC Access Audit and native Notification Log | Audited changes and persistent notifications, invalidated through per-user realtime events. |

## Communication lifecycle

1. A command verifies the recipient, role, channel consent, and current template or WhatsApp reply window. It stores a durable intent with a unique idempotency key and schedules a job after commit.
2. A worker rechecks the policy and records its attempt before passing the command to the network-free transport. Voice and SMS use Exotel Voice v1 and SMS v1 contracts. WhatsApp uses the Meta Cloud API contract. Acceptance and later delivery or call progress are separate. Refusal and timeout remain distinct. The scheduler recreates missed work and never retries uncertain sends automatically.
3. Receipts are recorded under unique event keys and progress does not regress when delayed lower states arrive. Opt-outs suppress queued work. CRM Call Log holds call status, duration and the linked wrap-up. Connected simulations can expose a synthetic playback sample through the authenticated recording endpoint.
4. Campaign approval freezes the template fingerprint and recipient preview. A separate manager approves it. Queueing checks current eligibility again and preserves per-recipient intent IDs.

```mermaid
sequenceDiagram
    participant Staff
    participant Frappe
    participant DB as MariaDB
    participant Worker
    participant Fixture
    Staff->>Frappe: Queue WhatsApp, SMS or voice request
    Frappe->>DB: Validate recipient and consent, write unique intent
    DB-->>Worker: Publish after commit or recover via scheduler
    Worker->>DB: Recheck eligibility, write dispatch attempt
    Worker->>Fixture: Submit provider-format request
    Fixture-->>Worker: Accept, reject, throttle or time out
    Fixture-->>Frappe: Verify and correlate simulated callback
    Frappe->>DB: Store event and advance the projection
    Frappe-->>Staff: Notify after commit and reload permitted records
```

Lead creation records a stable intake key and creates channel endpoints pending review. Reviewed assignment locks the lead and workload, verifies the preview and updates the native owner. Revocation writes consent evidence and suppresses queued requests. Dispatch checks consent again before acceptance. Template campaigns follow draft, audience preview, independent approval, dispatch and delivery reporting. The manager inspector shows only scoped operational fields. The fixture origins are reserved `.invalid` hosts and remain in process.

## Future provider work

The [Day 1 implementation handover](implementation/DAY-1.md) covers the installed native components, simulated provider contracts and workspace migration. The [Exotel integration plan](EXOTEL-INTEGRATION.md) covers future live transport, verified webhook ingress, sender onboarding, private recording storage and call-leg accounting. Teams beyond a single admissions group need explicit team scopes and verification of installed upstream routes before using applicant data.

## Counsellor performance

The dashboard combines a current caseload snapshot with activity from a selected, inclusive range in the site timezone. The caseload uses current lead owners and open admissions ToDos. Requests count by creator, inbound calls by receiving agent, notes by author, and follow-up completions and stage changes by the person who recorded the action. Received leads count ownership changes. Reassignment updates the caseload without changing activity attribution. Historical activity that points to a reassigned lead still counts in a counsellor’s totals and displays without the lead identity or link.

Communication breakdowns show the current outcome of each request started in the period. Outbound answer rate uses completed, busy and no-answer outcomes. Uncertain, failed and pending requests appear in the breakdown. Time to first outreach measures the first submitted individual call or message after the latest recorded handoff to the counsellor within the period. Only handoffs with qualifying outreach enter the average. On-time completion uses the due time recorded when the follow-up was closed. Only completions with a recorded due time enter that rate. Reopened follow-ups use their latest completion. Activity sourced from stage transitions, structured ownership changes and completion metadata begins when the tracking fields are installed. Existing call, message and note records count where the original actor is available.

Managers can create feedback, recognition or a flag, choose its visibility and resolve flags with an audit record. Counsellors access their own explicitly shared reviews through the workspace. The review DocType remains manager-scoped, including direct Frappe REST reads.

## Counselling reference and sharing

The library covers programme details, FAQs, guides, links and shared talking points. Managers control catalogue visibility, publication and the applicant-facing message. The reference panel starts from the lead’s linked programme, or from a unique catalogue match for the existing programme text. Counsellors can browse alternatives, and the enquiry’s recorded interest changes only through the explicit lead action. Personal reference notes are scoped to their author and stay separate from lead activity and the shared catalogue.

The WhatsApp preview combines the approved public text and HTTPS link. The sharing command verifies the lead, published resource and preview revision before creating a normal WhatsApp reply intent. Dispatch rechecks consent, the reply window and the resource revision. Archiving a resource, disabling its programme or changing its public text stops queued shares. Managers can simulate the applicant response in Integration diagnostics after a counsellor sends an approved template.

See the [workspace API](API.md), [Day 3 record](implementation/DAY-3.md), and [founder walkthrough](implementation/FOUNDER-DEMO.md).
