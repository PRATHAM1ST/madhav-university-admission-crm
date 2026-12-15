"""Shared request field descriptions and fictional values used by the API reference."""
LEAD = "CRM-LEAD-DEMO-0001"
TASK = "TODO-DEMO-0001"
USER = "counsellor@example.test"
PROGRAMME = "B.Tech Computer Science"
DAY = "2026-11-01"
APPOINTMENT = "2027-02-08T10:30:00"
EVENT = "example-event-001"
TEMPLATE = "UC-TEMPLATE-DEMO-0001"
ENDPOINT = "UC-ENDPOINT-DEMO-0001"
INTENT = "UC-OUTBOX-DEMO-0001"

# Examples describe the JSON value. The generator also encodes arrays and objects for the playground's query inputs.
FIELDS = {
    "action": ("Action to perform.", "Grant"),
    "active": ("Set to 1 for an active programme or 0 to hide it.", 1),
    "activity": ("Set to 1 to include activity results or 0 to search records only.", 1),
    "actor": ("Filter by the actor's name or user ID.", USER),
    "archived": ("Set to 1 for archived notes or 0 for active notes.", 0),
    "assigned_to": ("Frappe user ID of the counsellor receiving the lead.", USER),
    "assignment": ("Assignment view. Use intake for unassigned leads.", "intake"),
    "attachment": ("Private File ID returned by the media upload endpoint.", "FILE-DEMO-0001"),
    "before": ("Pagination cursor from the previous response. Omit to start with the newest results.", "2027-02-01 10:30:00|note-COMMENT-DEMO-0001"),
    "body": ("Main text to save.", "Bring a copy of your application."),
    "campus": ("Campus name to filter by.", "Main Campus"),
    "category": ("Category used to group performance reviews.", "Lead management"),
    "channel": ("Communication channel, such as WhatsApp, SMS, or Voice where supported.", "WhatsApp"),
    "city": ("City name.", "Sirohi"),
    "columns": ("List of column keys to include in the saved lead view.", ["programme", "stage"]),
    "confirmed": ("Use 0 to preview the import. Use 1 to confirm the import.", 0),
    "content": ("Text to submit.", "Your application checklist is ready."),
    "counsellor": ("Frappe user ID of the counsellor.", USER),
    "count": ("Maximum number of rows to return.", 20),
    "cycle": ("Admission cycle label.", "2027–28"),
    "decision": ("Review decision to apply.", "Submit"),
    "degree": ("Degree awarded by the programme.", "B.Tech"),
    "designation": ("Counsellor designation used to select eligible assignees.", "Admissions Counsellor"),
    "details": ("Object containing the applicant profile fields to change.", {"uc_city": "Sirohi"}),
    "discussion": ("Summary of what the counsellor and applicant discussed.", "Reviewed the application checklist."),
    "due": ("Task due date and time in the campus time zone, without a UTC offset.", APPOINTMENT),
    "email": ("Applicant email address.", "applicant@example.test"),
    "enabled": ("Set to 1 to enable the provider account or 0 to disable it.", 1),
    "end": ("Last date to include, in YYYY-MM-DD format.", "2026-11-30"),
    "endpoint": ("Recipient endpoint ID returned in the lead details.", ENDPOINT),
    "entity": ("Record type to search. Omit to search across types.", "leads"),
    "event_key": ("Stable client reference used to deduplicate an event.", EVENT),
    "evidence": ("Short explanation of how the consent or identity was verified.", "Applicant confirmed the recipient in person."),
    "expected_endpoint": ("Endpoint ID from the lead details. The request stops if the recipient changes.", ENDPOINT),
    "feedback": ("Reviewer's feedback for the selected period.", "Followed up on all assigned applications."),
    "filename": ("Name of the attachment, including its extension and without a directory path.", "checklist.pdf"),
    "filters": ("Object containing field filters.", {"programme": PROGRAMME}),
    "first_name": ("Applicant's given name.", "Asha"),
    "focus": ("Exact activity key from a timeline or search result. Omit to see the full timeline.", "note-COMMENT-DEMO-0001"),
    "follow_up": ("Follow-up date and time in the campus time zone, without a UTC offset.", APPOINTMENT),
    "followups": ("Set to 1 to show only leads with a follow-up due date.", 1),
    "idempotency_key": ("Client-generated key for one logical request. Reuse it when retrying the same request.", "example-request-001"),
    "include_counts": ("Set to 1 to include result totals or 0 to skip counting.", 1),
    "intake": ("Admission intake label to filter by.", "2027–28"),
    "intent": ("Communication request ID from the outbox.", INTENT),
    "issue_only": ("Set to 1 for requests with issues or 0 for all requests.", 0),
    "kind": ("Record or activity category used by this operation.", "Note"),
    "label": ("Display name of the saved lead view.", "New enquiries"),
    "last_name": ("Applicant's family name.", "Rao"),
    "layout": ("Dockview layout object. Read the current layout before replacing it.", {"grid": {}, "panels": {}}),
    "lead": ("CRM Lead record ID, as shown in the lead URL.", LEAD),
    "leads": ("List of CRM Lead record IDs.", [LEAD]),
    "limit": ("Maximum number of results per category. Use 0 for the endpoint default.", 10),
    "lost_reason": ("Reason the enquiry did not progress, used when moving to Not interested.", "Chose another institution"),
    "manage": ("Set to 1 to include the manager catalogue view or 0 for the published view.", 0),
    "message": ("ID of the incoming WhatsApp message to mark as read.", "UC-PROVIDER-EVENT-DEMO-0001"),
    "metric": ("Dashboard metric key used to select the drilldown.", "total"),
    "mode": ("Saved lead view layout. Use table or board.", "table"),
    "name": ("Frappe record ID for this operation.", "RECORD-DEMO-0001"),
    "names": ("List of up to eight recent CRM Lead record IDs.", [LEAD]),
    "next_action": ("Next action agreed with the applicant.", "Send the document checklist."),
    "note": ("Call summary note.", "The applicant asked for a campus visit."),
    "notes": ("Instructions or context for the follow-up task.", "Ask whether the documents are ready."),
    "offset": ("Number of rows to skip for pagination.", 0),
    "operation": ("Communication operation. Choose Template, Reply, or Call for the selected channel.", "Template"),
    "other": ("CRM Lead ID of the other duplicate candidate.", "CRM-LEAD-DEMO-0002"),
    "outcome": ("Result of the task or review, recorded as text.", "Applicant confirmed receipt."),
    "overview": ("Short description of the academic programme.", "An undergraduate computer science programme."),
    "phone": ("Recipient phone number with country code, shown here with a fictional number.", "+12025550123"),
    "preview_hash": ("Preview hash returned by assignments.preview for the same leads and strategy.", "example-preview-hash"),
    "preview_key": ("Key returned by sms.preview for the same rendered message and endpoint.", "example-sms-preview-key"),
    "previous": ("Lead's current stage. Used to detect a stage change since the record was opened.", "New"),
    "priority": ("Priority for the lead or task, using the values accepted by this operation.", "High"),
    "programme": ("Admissions programme name.", PROGRAMME),
    "purpose": ("Reason for sending the campaign.", "Share application deadlines with interested applicants."),
    "query": ("Free-text search term.", "application"),
    "reaction": ("Emoji reaction to the WhatsApp message identified by reply_to.", "👍"),
    "reason": ("Explanation to record with the decision.", "Audience needs a second review."),
    "recent": ("List of up to eight recent lead IDs. For a query parameter, encode the list as JSON.", [LEAD]),
    "recipient": ("Recipient endpoint ID returned in the lead details.", ENDPOINT),
    "reply_to": ("WhatsApp conversation item key that this reply or reaction refers to.", "in-UC-PROVIDER-EVENT-DEMO-0001"),
    "request_key": ("Client-generated key identifying one follow-up creation request.", "example-follow-up-001"),
    "resolution": ("Text describing how the performance flag was resolved.", "Reviewed with the counsellor."),
    "resource": ("Reference resource ID returned by knowledge.library.", "UC-RESOURCE-DEMO-0001"),
    "revision": ("Current draft revision returned by calls.draft.", 0),
    "scenario": ("Simulated provider outcome for this request.", "Success"),
    "scheduled_at": ("Future campaign send time in the campus time zone without a UTC offset.", APPOINTMENT),
    "search": ("Text used to filter results.", "application"),
    "share_text": ("Public excerpt used when sharing the reference resource.", "See the application checklist."),
    "shareable": ("Set to 1 to allow the published resource to be shared or 0 to keep it internal.", 0),
    "snapshot_hash": ("Campaign audience snapshot hash returned by campaigns.preview_campaign.", "example-snapshot-hash"),
    "source": ("Lead source or origin of the recorded evidence, depending on the operation.", "Referral"),
    "source_key": ("Client reference that identifies one enquiry creation request.", "example-enquiry-001"),
    "stage": ("Admissions stage, such as New or Interested.", "Interested"),
    "start": ("First date to include, in YYYY-MM-DD format.", DAY),
    "state": ("Publication state of the reference resource.", "Draft"),
    "status": ("Provider status to apply to the simulated receipt.", "Delivered"),
    "strategy": ("Distribution strategy to use when assigning enquiries.", "balanced"),
    "subject": ("Programme subject area.", "Computer Science"),
    "task_offset": ("Number of task rows to skip for pagination.", 0),
    "team": ("Team name to filter by.", "Admissions"),
    "template": ("Approved communication template record ID.", TEMPLATE),
    "title": ("Display title of the record to save.", "Application checklist"),
    "url": ("Public URL for the reference resource.", "https://example.com/admissions/checklist"),
    "value": ("Optional metric value that narrows the drilldown.", "Interested"),
    "values": ("Object containing the fields to save in the call draft.", {"note": "Applicant requested a callback."}),
    "version": ("Shareable resource version returned by the reference catalogue.", "example-share-version"),
    "visibility": ("Review audience. Use Managers only or Shared.", "Managers only"),
}

FORMATS = {
    "start": "date", "end": "date", "due": "local-date-time", "follow_up": "local-date-time",
    "scheduled_at": "local-date-time", "email": "email", "url": "uri",
}

RECORD_NAMES = {
    "calls": ("CRM Call Log ID.", "CRM-CALL-LOG-DEMO-0001"),
    "campaigns": ("Campaign record ID.", "UC-CAMPAIGN-DEMO-0001"),
    "diagnostics": ("Communication request ID from the outbox.", INTENT),
    "lead_workspace": FIELDS["lead"],
    "notifications": ("Notification record ID. Omit to mark all your notifications as read.", "NOTIFICATION-DEMO-0001"),
    "performance": ("Performance review or flag record ID.", "UC-REVIEW-DEMO-0001"),
    "productivity": ("Follow-up ToDo record ID.", TASK),
    "sms": ("Failed SMS communication request ID to retry.", INTENT),
    "whatsapp": ("WhatsApp template record ID.", TEMPLATE),
}


def field_details(operation, name):
    module, _, function = operation.rpartition(".")
    if name == "name":
        return RECORD_NAMES.get(module, FIELDS[name])
    if module == "knowledge" and name == "programme":
        return "Programme catalogue record ID.", "UC-PROGRAMME-DEMO-0001"
    if module == "calls" and function == "simulate_inbound" and name == "scenario":
        return "Inbound simulation outcome. Choose Connected, Ringing, or Missed.", "Connected"
    return FIELDS.get(name)
