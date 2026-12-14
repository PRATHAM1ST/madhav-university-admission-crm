"""Development-only schema source. Regenerate tracked JSON with python scripts/generate_schema.py."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "university_communications" / "university_communications"
ROOT.mkdir(parents=True, exist_ok=True)
(ROOT / "__init__.py").touch()
(ROOT / "doctype").mkdir(exist_ok=True)
(ROOT / "doctype" / "__init__.py").touch()


def field(name, kind="Data", options=None, **kwargs):
    return dict(fieldname=name, label=name.replace("_", " ").title(), fieldtype=kind, **({"options": options} if options else {}), **kwargs)


def make(name, fields, *, config=False, manager=False, immutable=False, title=None):
    slug = name.lower().replace(" ", "_")
    directory = ROOT / "doctype" / slug
    directory.mkdir(exist_ok=True)
    (directory / "__init__.py").touch()
    permissions = [{"role": "System Manager", "read": 1, "write": int(config), "create": int(config), "delete": 0, "report": 1}]
    permissions += [{"role": "Admissions Manager", "read": 1, "write": int(config), "create": int(config), "report": 1}]
    if not manager:
        permissions.append({"role": "Admissions Counsellor", "read": 1})
    schema = dict(doctype="DocType", name=name, module="University Communications", engine="InnoDB", autoname="hash", field_order=[f["fieldname"] for f in fields], fields=fields, permissions=permissions, track_changes=1, sort_field="creation", sort_order="DESC", title_field=title)
    (directory / (slug + ".json")).write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    base = "ImmutableRecord" if immutable else "Document"
    import_line = "from university_communications.records import ImmutableRecord" if immutable else "from frappe.model.document import Document"
    (directory / (slug + ".py")).write_text(f'{import_line}\n\n\nclass {name.replace(" ", "")}({base}):\n    pass\n', encoding="utf-8")


def link(name, target, **kw):
    return field(name, "Link", target, **kw)


lead = lambda: link("lead", "CRM Lead", reqd=1, search_index=1)
account = lambda: link("provider_account", "UC Provider Account", reqd=1)
channel = lambda: field("channel", "Select", "WhatsApp\nSMS\nVoice", reqd=1)
unique = lambda name: field(name, reqd=1, unique=1)
text = lambda name: field(name, "Small Text")
dt = lambda name: field(name, "Datetime")

make("UC Provider Account", [unique("account_key"), field("title", reqd=1), field("provider", "Select", "Dummy", default="Dummy", reqd=1), channel(), field("enabled", "Check", default="1"), field("sender_identity"), field("region", default="India"), field("currency_code", default="INR")], config=True, manager=True, title="title")
make("UC Template", [unique("template_revision_key"), field("title", reqd=1), account(), channel(), field("purpose", default="Admissions updates", reqd=1), field("language", default="en"), field("revision", "Int", default="1"), field("approval_status", "Select", "Draft\nApproved\nPaused\nRejected", default="Draft"), field("body", "Text", reqd=1),
    field("category", "Select", "UTILITY\nMARKETING", default="UTILITY"), field("header_text"), field("footer_text"),
    field("quick_reply_buttons", "Small Text", description="Optional WhatsApp labels, one per line. Up to three."),
    field("provider_template_id", read_only=1), field("provider_status", read_only=1),
    field("dlt_pe_id"), field("dlt_header"), field("dlt_content_id")], config=True, title="title")
make("UC Endpoint", [unique("identity_key"), lead(), account(), channel(), field("identity_type", "Select", "E164\nWhatsApp ID\nBSUID", default="E164"), field("external_identity", reqd=1), field("phone_e164"), field("mapping_status", "Select", "Verified\nReview\nSuperseded", default="Review"),
    text("verification_evidence"), dt("verified_at"), link("verified_by", "User"), dt("last_customer_message_at")])
make("UC Consent Event", [unique("evidence_key"), lead(), link("endpoint", "UC Endpoint", reqd=1), channel(), field("purpose", default="Admissions updates"), field("action", "Select", "Grant\nRevoke", reqd=1), field("consent_source"), text("evidence"), dt("occurred_at"), link("recorded_by", "User")], immutable=True)
make("UC Suppression", [unique("scope_key"), lead(), link("endpoint", "UC Endpoint", reqd=1), channel(), field("active", "Check", default="1"), text("reason"), dt("effective_at")])
make("UC Outbox", [unique("idempotency_key"), field("payload_hash", reqd=1), lead(), account(), channel(), link("endpoint", "UC Endpoint", reqd=1), link("template", "UC Template"), field("template_hash"), field("operation", "Select", "Template\nReply\nCall", reqd=1), field("purpose", default="Admissions updates"), field("content", "Text"), field("variables_json", "JSON"), link("requested_by", "User", reqd=1), field("state", "Select", "Queued\nDispatching\nAccepted\nSent\nDelivered\nRead\nRinging\nIn Progress\nCompleted\nBusy\nNo Answer\nFailed\nUnknown\nSuppressed\nCancelled", default="Queued", search_index=1), field("scenario", "Select", "Success\nRejected\nTimeout\nDelayed\nRate Limited\nConnected\nBusy\nNo Answer", default="Success"), field("provider_object_id"), field("attempt_count", "Int"), dt("expires_at"), dt("lease_until"), text("reason"), link("crm_call_log", "CRM Call Log"), link("campaign", "UC Campaign"), field("sms_segments", "Int"), field("sms_encoding"),
    link("reference_resource", "UC Reference Resource"), field("reference_version")])
make("UC Dispatch Attempt", [unique("attempt_key"), lead(), link("outbox", "UC Outbox", reqd=1), account(), field("attempt_number", "Int", reqd=1), dt("started_at"), dt("completed_at"), field("request_fingerprint"), field("provider_object_id"), field("outcome"), text("reason")], immutable=True)
make("UC Provider Event", [unique("event_key"), lead(), link("outbox", "UC Outbox"), account(), channel(), field("event_type", "Select", "Status\nIncoming\nReconciliation", reqd=1), field("normalized_status"), field("content", "Text"), field("provider_object_id"), field("payload_hash", reqd=1), dt("occurred_at"), field("processing_state", "Select", "Processed\nQuarantined", default="Processed"), text("processing_error")], immutable=True)
make("UC Recording Asset", [lead(), link("crm_call_log", "CRM Call Log", reqd=1), account(), field("state", "Select", "Not requested\nPending\nReady\nAbsent\nDeleted", default="Absent"), text("reason")])
make("UC Campaign", [unique("campaign_key"), field("title", reqd=1), text("purpose"), field("channel", "Select", "WhatsApp\nSMS"),
    link("template", "UC Template", reqd=1), field("template_hash"), field("snapshot_template", "JSON"),
    field("state", "Select", "Draft\nPreview\nApproved\nRejected\nQueued\nStopped", default="Draft", search_index=1),
    field("audience_json", "JSON"), field("audience_filters", "JSON"), field("audience_snapshot_hash"),
    field("eligible_count", "Int"), field("excluded_count", "Int"), dt("scheduled_at"), dt("review_requested_at"),
    link("created_by", "User"), link("prepared_by", "User"), link("approved_by", "User"), dt("approved_at"), dt("queued_at"),
    dt("completed_at"), text("review_reason")], manager=True, title="title")
make("UC Campaign Recipient", [unique("recipient_key"), link("campaign", "UC Campaign", reqd=1), lead(), link("endpoint", "UC Endpoint"),
    field("eligibility_state", "Select", "Eligible\nSuppressed\nInvalid", reqd=1), text("decision_reason"), field("endpoint_fingerprint"),
    field("rendered_message", "Text"), field("sms_segments", "Int"), text("execution_reason"), link("outbox", "UC Outbox")], manager=True)
make("UC Access Audit", [unique("audit_key"), link("lead", "CRM Lead", search_index=1), link("actor", "User", reqd=1), field("action", reqd=1), field("target_name"), dt("occurred_at"), text("reason"), link("subject_user", "User"), field("before_value"), field("after_value")], immutable=True)
make("UC Performance Review", [
    link("counsellor", "User", reqd=1, search_index=1), link("reviewed_by", "User", reqd=1),
    field("kind", "Select", "Feedback\nRecognition\nFlag", reqd=1), field("category", reqd=1),
    field("title", reqd=1), field("feedback", "Text", reqd=1),
    field("period_start", "Date", reqd=1), field("period_end", "Date", reqd=1),
    field("visibility", "Select", "Managers only\nShared", reqd=1),
    field("state", "Select", "Open\nResolved"), link("resolved_by", "User"),
    dt("resolved_at"), text("resolution"),
], manager=True, title="title")
make("UC Programme", [
    unique("title"), field("degree", reqd=1), field("subject", reqd=1),
    field("overview", "Text"), field("active", "Check", default="1"),
], manager=True, title="title")
make("UC Reference Resource", [
    field("title", reqd=1), link("programme", "UC Programme"), field("kind", reqd=1),
    field("body", "Text"), field("url", "Small Text"),
    field("state", "Select", "Draft\nPublished\nArchived", default="Draft", reqd=1),
    field("shareable", "Check", default="0"), field("share_text", "Text"),
], manager=True, title="title")
make("UC Personal Reference Note", [
    field("title", reqd=1), link("programme", "UC Programme"),
    field("body", "Text", reqd=1), field("archived", "Check", default="0"),
], title="title")
