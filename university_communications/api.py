"""Authenticated Frappe commands for the Admissions Connect workspace."""
from datetime import timedelta
import json
import re
from string import Formatter
import uuid
import frappe
from frappe.utils import cint, get_datetime, now_datetime
from university_communications.demo import require_simulation, simulation_enabled
from university_communications.domain import CHANNELS, LOST_REASONS, SCENARIOS, STAGES, VOICE_SCENARIOS, fingerprint, normalize_phone, render_template, sms_segments
from university_communications.native import provider_tools
from university_communications.permissions import require_staff, require_manager, require_lead, is_manager, visible_lead_select
from university_communications.policy import audit, current_endpoint, decision, endpoint_for, template_fingerprint

LEAD_FIELDS = ["name", "first_name", "last_name", "lead_name", "email", "mobile_no", "lead_owner", "status", "uc_programme", "uc_cycle", "uc_city", "uc_stage", "uc_priority", "uc_next_follow_up", "uc_source_label", "uc_is_demo", "modified"]


def parse(value):
    return frappe.parse_json(value) if isinstance(value, str) else value


def checked_text(value, label, limit=200, required=True):
    value = str(value or "").strip()
    if (required and not value) or len(value) > limit:
        frappe.throw(f"{label} must contain between {1 if required else 0} and {limit} characters.")
    return value


def lock(doctype, name):
    # Only internal constant DocTypes reach this helper; values are parameterized.
    frappe.db.sql(f"select name from `tab{doctype}` where name=%s for update", (name,))


def public_intent(doc):
    return {k: doc.get(k) for k in ("name", "lead", "channel", "content", "state", "reason", "creation", "crm_call_log", "sms_segments", "sms_encoding", "scenario")}


def render_for_lead(template, lead):
    names = {name for _, name, _, _ in Formatter().parse(template.body) if name is not None}
    values = {"first_name": lead.first_name, "programme": lead.uc_programme}
    variables = {key: values.get(key) for key in names}
    try:
        return render_template(template.body, variables), variables
    except ValueError as exc:
        frappe.throw(str(exc))


@frappe.whitelist()
def bootstrap():
    require_staff()
    user = frappe.session.user
    manager = is_manager()
    programmes = frappe.get_list(
        "CRM Lead", filters={"uc_programme": ["is", "set"]}, pluck="uc_programme",
        group_by="uc_programme", order_by="uc_programme asc", limit_page_length=1000,
    )
    return {
        "user": user, "full_name": frappe.db.get_value("User", user, "full_name"), "is_manager": manager,
        "mode": "Dummy" if simulation_enabled() else "Disabled", "stages": STAGES, "lost_reasons": LOST_REASONS,
        "can_export": manager and frappe.has_permission("CRM Lead", "export"),
        "site_timezone": frappe.db.get_single_value("System Settings", "time_zone"), "site": frappe.local.site,
        "realtime_port": cint(frappe.conf.get("uc_realtime_port")), "templates": approved_templates(),
        "provider_tools": provider_tools(), "programmes": programmes,
    }


@frappe.whitelist()
def approved_templates():
    require_staff()
    return frappe.get_list("UC Template", filters={"approval_status": "Approved"},
                           fields=["name", "title", "channel", "provider_account", "body", "language", "header_text", "footer_text",
                                   "category", "quick_reply_buttons", "dlt_header", "dlt_pe_id", "dlt_content_id"],
                           order_by="title asc, name asc", limit_page_length=200)


@frappe.whitelist()
def list_leads(search="", stage="", priority="", offset=0, followups=0, assignment=""):
    """List the admissions leads available to the signed-in user.

    :param search: Match a lead name, programme, or mobile number.
    :example search: "Asha"
    :sample: {"search": "Asha"}
    """
    require_staff()
    filters = {}
    if assignment == "intake":
        from university_communications.assignments import counsellors
        require_manager()
        active = [member.name for member in counsellors()]
        if active:
            filters["lead_owner"] = ["not in", active]
    if stage:
        filters["uc_stage"] = stage
    if priority:
        filters["uc_priority"] = priority
    if cint(followups):
        filters["uc_next_follow_up"] = ["is", "set"]
    search = checked_text(search, "Search", 120, required=False)
    or_filters = [["lead_name", "like", f"%{search}%"], ["uc_programme", "like", f"%{search}%"], ["mobile_no", "like", f"%{search}%"]] if search else None
    rows = frappe.get_list("CRM Lead", fields=LEAD_FIELDS, filters=filters, or_filters=or_filters, order_by="uc_next_follow_up asc, name asc" if cint(followups) else "modified desc, name desc", limit_start=max(0, cint(offset)), limit_page_length=51)
    owner_ids = {row.lead_owner for row in rows if row.lead_owner}
    owners = {row.name: row.full_name for row in frappe.get_all(
        "User", filters={"name": ["in", list(owner_ids)]}, fields=["name", "full_name"],
    )} if owner_ids else {}
    for row in rows:
        row["assigned_name"] = owners.get(row.lead_owner)
    return {"items": rows[:50], "has_more": len(rows) > 50}


@frappe.whitelist()
def overview():
    require_staff()
    visible = visible_lead_select(["name", "uc_stage", "uc_priority", "uc_next_follow_up"])
    tomorrow = now_datetime().date() + timedelta(days=1)
    totals, = frappe.db.sql(f"""
        select count(*) as total,
               count(case when uc_stage='Interested' then 1 end) as interested,
               count(case when uc_stage='Application' then 1 end) as applications,
               count(case when uc_next_follow_up < %(tomorrow)s then 1 end) as follow_ups,
               count(case when uc_priority='High' then 1 end) as `high_priority`
        from ({visible}) visible
    """, {"tomorrow": tomorrow}, as_dict=True)
    return {**totals, "capped": False}


@frappe.whitelist()
def lead_detail(name):
    """Read an applicant's profile, recipient policy and admissions history.

    :param name: CRM Lead record ID from the lead list or applicant URL.
    :example name: "CRM-LEAD-DEMO-0001"
    """
    from university_communications.consent import summaries
    from university_communications.lead_workspace import PROFILE_FIELDS, last_contacts

    doc = require_lead(name)
    endpoints = summaries(name)
    lead = {k: doc.get(k) for k in (*LEAD_FIELDS, *PROFILE_FIELDS, "uc_lost_reason")}
    lead["last_contact"] = last_contacts([name]).get(name)
    lead["assigned_name"] = frappe.db.get_value("User", doc.lead_owner, "full_name") if doc.lead_owner else None
    return {
        "lead": lead,
        "endpoints": endpoints,
        "outbox": frappe.get_list("UC Outbox", filters={"lead": name},
                                  fields=["name", "channel", "content", "state", "reason", "creation", "crm_call_log", "scenario", "sms_segments"],
                                  order_by="creation desc, name desc", limit_page_length=100),
        "incoming": frappe.get_list("UC Provider Event", filters={"lead": name, "event_type": "Incoming"},
                                    fields=["name", "channel", "content", "creation"], order_by="creation desc, name desc", limit_page_length=100),
        "notes": frappe.get_all("Comment", filters={"reference_doctype": "CRM Lead", "reference_name": name, "comment_type": "Comment"},
                                fields=["name", "content", "creation", "comment_by"], order_by="creation desc, name desc", limit=50),
        "tasks": frappe.get_all("ToDo", filters={"reference_type": "CRM Lead", "reference_name": name, "status": "Open", "uc_follow_up": 1},
                                fields=["name", "description", "date", "uc_due_at", "allocated_to", "status"], order_by="uc_due_at asc, name asc", limit=100),
    }


@frappe.whitelist(methods=["POST"])
def create_lead(first_name, programme, phone, last_name="", email="", city="", cycle="2027–28", source="Manual enquiry", source_key=None):
    require_staff()
    first_name = checked_text(first_name, "First name", 80)
    programme = checked_text(programme, "Programme", 120)
    try:
        phone = normalize_phone(phone)
    except ValueError as exc:
        frappe.throw(str(exc))
    email = checked_text(email, "Email", 140, required=False)
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        frappe.throw("Enter a valid email address.")
    source_key = checked_text(source_key or str(uuid.uuid4()), "Intake identity", 100)
    existing = frappe.db.get_value("CRM Lead", {"uc_source_key": source_key})
    if existing:
        return {"name": require_lead(existing).name, "existing": True}
    status = frappe.db.get_value("CRM Lead Status", {"lead_status": "New"}) or frappe.db.get_value("CRM Lead Status", {}, "name")
    doc = frappe.get_doc({"doctype": "CRM Lead", "first_name": first_name, "last_name": checked_text(last_name, "Last name", 80, required=False), "email": email, "mobile_no": phone, "lead_owner": frappe.session.user, "status": status, "uc_programme": programme, "uc_cycle": checked_text(cycle, "Admission cycle", 40), "uc_city": checked_text(city, "City", 80, required=False), "uc_stage": "New", "uc_priority": "Normal", "uc_source_key": source_key, "uc_source_label": checked_text(source, "Source", 80)})
    doc.insert()
    create_endpoints(doc)
    audit("Lead created", lead=doc.name, target=doc.name)
    from university_communications.lead_workspace import duplicates

    return {"name": doc.name, "existing": False, "possible_matches": len(duplicates(doc.name))}


def create_endpoints(lead, *, verified_fixture=False):
    for channel in CHANNELS:
        account = frappe.db.get_value("UC Provider Account", {"account_key": "dummy-" + channel.lower()})
        key = fingerprint({"lead": lead.name, "account": account, "identity": lead.mobile_no})
        if not frappe.db.exists("UC Endpoint", {"identity_key": key}):
            fixture = verified_fixture and lead.uc_is_demo
            frappe.get_doc({"doctype": "UC Endpoint", "identity_key": key, "lead": lead.name, "provider_account": account, "channel": channel, "identity_type": "E164", "external_identity": lead.mobile_no, "phone_e164": lead.mobile_no,
                            "mapping_status": "Verified" if fixture else "Review",
                            "verification_evidence": "Fictional demo fixture" if fixture else None,
                            "verified_at": now_datetime() if fixture else None,
                            "verified_by": frappe.session.user if fixture else None}).insert(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def update_lead(name, stage=None, priority=None, assigned_to=None, lost_reason=None):
    doc = require_lead(name, write=True, for_update=True)
    if stage is not None:
        if stage not in STAGES:
            frappe.throw("Choose a valid admission stage.")
        doc.uc_stage = stage
        if lost_reason is not None:
            doc.uc_lost_reason = lost_reason
    if priority is not None:
        if priority not in ("Normal", "High"):
            frappe.throw("Choose a valid priority.")
        doc.uc_priority = priority
    if assigned_to and assigned_to != doc.lead_owner:
        require_manager()
        if not frappe.db.get_value("User", assigned_to, "enabled") or not ({"Admissions Counsellor", "Admissions Manager"} & set(frappe.get_roles(assigned_to))):
            frappe.throw("Choose an active admissions team member.")
        from university_communications.assignments import move_lead
        move_lead(doc, assigned_to)
    else:
        doc.save()
    audit("Lead updated", lead=name, target=name, reason=f"Stage: {doc.uc_stage}; priority: {doc.uc_priority}; assigned to: {doc.lead_owner}")
    return {"name": name}


@frappe.whitelist()
def team_members():
    require_manager()
    return frappe.db.sql("select distinct u.name, u.full_name from `tabUser` u join `tabHas Role` r on r.parent=u.name where u.enabled=1 and r.role in ('Admissions Counsellor','Admissions Manager') order by u.full_name", as_dict=True)


@frappe.whitelist(methods=["POST"])
def add_note(lead, content, follow_up=None):
    doc = require_lead(lead, write=True, for_update=True)
    content = checked_text(content, "Note", 2000)
    # Store escaped plain text in Frappe's rich-text Comment field.
    import html
    comment = doc.add_comment("Comment", html.escape(content))
    if follow_up:
        due = get_datetime(follow_up)
        if due <= now_datetime():
            frappe.throw("Choose a follow-up time in the future.")
        frappe.get_doc({"doctype": "ToDo", "allocated_to": doc.lead_owner, "description": html.escape(content), "reference_type": "CRM Lead", "reference_name": lead, "date": due.date(), "status": "Open", "uc_follow_up": 1, "uc_due_at": due}).insert(ignore_permissions=True)
        doc.uc_next_follow_up = frappe.db.get_value("ToDo", {"reference_type": "CRM Lead", "reference_name": lead, "status": "Open", "uc_follow_up": 1}, "uc_due_at", order_by="uc_due_at asc")
        doc.save()
    return {"name": comment.name}


@frappe.whitelist(methods=["POST"])
def complete_task(name, outcome=""):
    """Complete an admissions follow-up.

    :param name: ToDo record ID of the follow-up to complete.
    :example name: "TODO-DEMO-0001"
    """
    from university_communications.productivity import finish_task

    return finish_task(name, outcome)


@frappe.whitelist(methods=["POST"])
def record_consent(lead, channel, action, evidence, event_key=None, source="Recorded evidence", recipient=None):
    """Record a grant or revocation against a lead's communication recipient.

    :choices action: ["Grant", "Revoke"]
    :param source: Origin of the consent evidence, such as an in-person discussion.
    :example source: "In-person discussion"
    """
    from university_communications.notifications import lead_changed, lead_owner, notify

    require_lead(lead, write=True)
    if channel not in CHANNELS or action not in ("Grant", "Revoke"):
        frappe.throw("Choose a valid channel and consent action.")
    evidence = checked_text(evidence, "Consent evidence", 1000)
    source = checked_text(source, "Consent source", 140)
    endpoint = current_endpoint(lead, channel)
    if not endpoint or (recipient and endpoint != recipient):
        frappe.throw("Open the current recipient before changing consent.")
    lock("UC Endpoint", endpoint)
    mapping = frappe.db.get_value("UC Endpoint", endpoint, "mapping_status", for_update=True)
    if mapping == "Superseded" or (action == "Grant" and mapping != "Verified"):
        frappe.throw("Verify the current recipient before granting consent.")
    key = checked_text(event_key or str(uuid.uuid4()), "Evidence key", 100)
    existing = frappe.db.get_value("UC Consent Event", {"evidence_key": key}, ["name", "lead", "channel", "action", "evidence", "endpoint", "consent_source"], as_dict=True)
    if existing:
        if (existing.lead, existing.channel, existing.action, existing.evidence, existing.endpoint, existing.consent_source or "Recorded evidence") != (lead, channel, action, evidence, endpoint, source):
            frappe.throw("This evidence key already belongs to a different consent event.")
        return {"name": existing.name}
    event = frappe.get_doc({"doctype": "UC Consent Event", "evidence_key": key, "lead": lead, "endpoint": endpoint, "channel": channel, "action": action, "evidence": evidence, "consent_source": source, "occurred_at": now_datetime(), "recorded_by": frappe.session.user}).insert(ignore_permissions=True)
    key = fingerprint({"endpoint": endpoint, "purpose": "Admissions updates"})
    suppression = frappe.db.get_value("UC Suppression", {"scope_key": key})
    if suppression:
        frappe.db.set_value("UC Suppression", suppression, {"active": int(action == "Revoke"), "reason": evidence, "effective_at": now_datetime()})
    elif action == "Revoke":
        frappe.get_doc({"doctype": "UC Suppression", "scope_key": key, "lead": lead, "endpoint": endpoint, "channel": channel, "active": 1, "reason": evidence, "effective_at": now_datetime()}).insert(ignore_permissions=True)
    if action == "Revoke":
        frappe.db.sql("update `tabUC Outbox` set state='Suppressed', reason=%s where endpoint=%s and state='Queued'", ("Recipient opted out before dispatch.", endpoint))
        notify(f"{channel} consent revoked", "CRM Lead", lead, [lead_owner(lead)], source=event.name)
    lead_changed(lead)
    audit("Consent " + action.lower(), lead=lead, target=event.name, reason=evidence)
    return {"name": event.name}


@frappe.whitelist(methods=["POST"])
def send_message(lead, channel, idempotency_key, template=None, content="", operation="Template", scenario="Success", reply_to=None, attachment=None, reaction=None, expected_endpoint=None, preview_key=None):
    """Queue an eligible communication through the workspace provider.

    :param template: Approved template record ID. Required when operation is Template.
    :param content: Reply text. Supply it for a WhatsApp Reply unless the request uses a reaction or attachment.
    :param preview_key: Optional SMS preview key. Send it to confirm the rendered message and recipient have not changed.
    :choices channel: ["WhatsApp", "SMS", "Voice"]
    :choices operation: ["Template", "Reply", "Call"]
    :sample: {"channel": "WhatsApp", "operation": "Template", "template": "UC-TEMPLATE-DEMO-0001"}
    """
    require_lead(lead, write=True)
    return queue_intent(lead, channel, idempotency_key, template=template, content=content, operation=operation,
                        scenario=scenario, reply_to=reply_to, attachment=attachment, reaction=reaction,
                        expected_endpoint=expected_endpoint, preview_key=preview_key)


def queue_intent(lead, channel, idempotency_key, *, template=None, content="", operation="Template", scenario="Success", campaign=None, actor=None, reference_resource=None, reference_version=None, reply_to=None, attachment=None, reaction=None, expected_endpoint=None, preview_key=None):
    actor = actor or frappe.session.user
    scenarios = VOICE_SCENARIOS if channel == "Voice" else SCENARIOS
    if channel not in CHANNELS or scenario not in scenarios or operation not in ("Template", "Reply", "Call"):
        frappe.throw("Invalid communication request.")
    if (channel == "Voice") != (operation == "Call"):
        frappe.throw("Voice requires a call request; messages require WhatsApp or SMS.")
    key = checked_text(idempotency_key, "Idempotency key", 100)
    # Namespaced by actor; a key cannot reveal another user's command.
    key = fingerprint({"actor": actor, "key": key})
    payload = {"lead": lead, "channel": channel, "template": template or None, "content": content or "", "operation": operation, "scenario": scenario, "campaign": campaign}
    if reference_resource:
        payload.update({"reference_resource": reference_resource, "reference_version": reference_version})
    if preview_key:
        if channel != "SMS" or operation != "Template":
            frappe.throw("The preview key requires an SMS template.")
        payload["preview_key"] = checked_text(preview_key, "SMS preview key", 64)
    if reply_to or attachment or reaction:
        if channel != "WhatsApp" or operation != "Reply":
            frappe.throw("Quotes, reactions and attachments require a WhatsApp reply.")
        if reply_to:
            payload["reply_to"] = checked_text(reply_to, "Quoted message", 160)
        if attachment:
            payload["attachment"] = checked_text(attachment, "Attachment", 140)
        if reaction:
            if not reply_to or attachment or content or reaction not in ("👍", "❤️", "😊", "🙏"):
                frappe.throw("Choose a supported reaction and a message to react to.")
            payload["reaction"] = reaction
    payload_hash = fingerprint(payload)
    endpoint = endpoint_for(lead, channel)
    if not endpoint:
        frappe.throw("This lead has no verified channel recipient.")
    if expected_endpoint and endpoint != expected_endpoint:
        frappe.throw("The channel recipient changed. Refresh the applicant workspace before sending.")
    applicant = frappe.get_doc("CRM Lead", lead, for_update=True)
    if actor == frappe.session.user:
        applicant.check_permission("write")
    if channel == "Voice":
        lock("User", actor)
    # Serializes duplicate commands and consent changes for this endpoint.
    lock("UC Endpoint", endpoint)
    ep = frappe.get_doc("UC Endpoint", endpoint, for_update=True)
    if ep.mapping_status != "Verified":
        frappe.throw("The channel recipient changed. Refresh the applicant workspace before sending.")
    old = frappe.db.get_value("UC Outbox", {"idempotency_key": key}, for_update=True)
    if old:
        old = frappe.get_doc("UC Outbox", old)
        if old.payload_hash != payload_hash or old.endpoint != endpoint:
            frappe.throw("This request key was already used with different content.")
        return public_intent(old)
    if channel == "Voice":
        from university_communications.calls import agent_has_call
        if agent_has_call(actor):
            frappe.throw("Resolve or end the active call before starting another.")
    tpl = frappe.get_doc("UC Template", template) if template else None
    _, error = decision(ep, actor=actor, template=tpl, operation=operation, locked=True)
    if error:
        frappe.throw(error)
    variables = {}
    if operation == "Template":
        content, variables = render_for_lead(tpl, applicant)
        if preview_key and preview_key != sms_preview_key(tpl, endpoint, content):
            frappe.throw("The SMS preview changed. Review the updated message before queueing it.")
    elif operation == "Reply":
        content = checked_text(content, "Message", 1024 if attachment else 2000, required=not (attachment or reaction))
        if reply_to:
            from university_communications.whatsapp import quoted_message
            variables = quoted_message(lead, payload["reply_to"])
        if reaction:
            variables["reaction"] = reaction
            content = reaction
        if attachment:
            from university_communications.whatsapp_media import read_attachment
            details, _ = read_attachment(lead, payload["attachment"])
            if details["kind"] == "audio" and content:
                frappe.throw("Audio messages do not support a caption.")
            variables.update(attachment={"file": payload["attachment"], **details}, caption=content)
            content = content or details["filename"]
    else:
        content = "Simulated counsellor call"
    segments = sms_segments(content) if channel == "SMS" else {}
    doc = frappe.get_doc({"doctype": "UC Outbox", "idempotency_key": key, "payload_hash": payload_hash, "lead": lead, "provider_account": ep.provider_account, "endpoint": endpoint, "channel": channel, "template": template, "template_hash": template_fingerprint(tpl) if tpl else None, "operation": operation, "content": content, "variables_json": json.dumps(variables), "requested_by": actor, "state": "Queued", "scenario": scenario, "expires_at": now_datetime() + timedelta(hours=24), "campaign": campaign, "sms_segments": segments.get("segments"), "sms_encoding": segments.get("encoding"),
                           "reference_resource": reference_resource, "reference_version": reference_version}).insert(ignore_permissions=True)
    frappe.enqueue("university_communications.dispatch.dispatch_intent", name=doc.name, queue="short", enqueue_after_commit=True)
    return public_intent(doc)


def sms_preview_key(template, endpoint, content):
    return fingerprint({"template": template_fingerprint(template), "endpoint": endpoint, "body": content})


@frappe.whitelist(methods=["POST"])
def cancel_intent(name):
    """Cancel a communication request before it is submitted.

    :param name: Communication request ID from the outbox.
    :example name: "UC-OUTBOX-DEMO-0001"
    """
    doc = frappe.get_doc("UC Outbox", name)
    require_lead(doc.lead, write=True)
    lock("UC Outbox", name)
    doc.reload()
    if doc.state != "Queued":
        frappe.throw("Only a queued request can be cancelled. This request may already have been submitted.")
    frappe.db.set_value("UC Outbox", name, {"state": "Cancelled", "reason": "Cancelled by " + frappe.session.user})
    if doc.channel == "Voice":
        from university_communications.calls import schedule_waiting
        schedule_waiting()
    audit("Intent cancelled", lead=doc.lead, target=name)
    return {"name": name, "state": "Cancelled"}


@frappe.whitelist(methods=["POST"])
def simulate_receipt(name, status, event_key=None):
    """Apply a simulated provider receipt to a communication request.

    :param name: Communication request ID from the outbox.
    :example name: "UC-OUTBOX-DEMO-0001"
    """
    from university_communications.events import apply_dummy_status, apply_receipt

    require_manager()
    require_simulation()
    doc = frappe.get_doc("UC Outbox", name, for_update=True)
    require_lead(doc.lead, write=True)
    status = checked_text(status, "Callback status", 24)
    key = checked_text(event_key, "Callback identity", 100, required=False)
    if doc.provider_object_id:
        try:
            return apply_dummy_status(doc, status, event_key=key or None)
        except (KeyError, StopIteration, ValueError):
            frappe.throw("Choose a supported status for this provider callback.")
    # Ambiguous submissions have no provider ID to authenticate. Manager
    # reconciliation records a decision on the existing intent without resending.
    if status not in ("Failed", "Completed" if doc.channel == "Voice" else "Delivered"):
        frappe.throw("A provider callback requires an accepted request with a provider ID.")
    result = apply_receipt(name, status, key or name, reconciliation=True)
    if not result["duplicate"]:
        audit("Communication reconciled", lead=doc.lead, target=name, reason=status)
    return result


@frappe.whitelist(methods=["POST"])
def simulate_incoming(lead, content, event_key=None):
    from university_communications.notifications import lead_changed, lead_owner, notify
    from university_communications.providers import meta_envelope, meta_signature, read_meta_event

    require_manager()
    require_simulation()
    require_lead(lead, write=True)
    endpoint = endpoint_for(lead, "WhatsApp")
    if not endpoint:
        frappe.throw("A verified WhatsApp recipient is required.")
    ep = frappe.get_doc("UC Endpoint", endpoint, for_update=True)
    if ep.mapping_status != "Verified":
        frappe.throw("A verified WhatsApp recipient is required.")
    account = frappe.get_doc("UC Provider Account", ep.provider_account)
    if not account.enabled or account.provider != "Dummy":
        frappe.throw("Enable the WhatsApp simulator first.")
    content = checked_text(content, "Incoming message", 2000)
    event_key = checked_text(event_key, "Callback identity", 100, required=False)
    digest = fingerprint({"lead": lead, "endpoint": endpoint, "content": content})
    key = fingerprint({"account": ep.provider_account, "endpoint": endpoint, "key": event_key or str(uuid.uuid4())})
    old = frappe.db.get_value("UC Provider Event", {"event_key": key}, ["name", "payload_hash"], as_dict=True)
    if old:
        if old.payload_hash != digest:
            frappe.throw("Event key reused with different content.")
        return {"name": old.name}
    now = now_datetime()
    sender = ep.phone_e164.lstrip("+")
    body = json.dumps(meta_envelope(messages=[{"from": sender, "id": "wamid." + key, "timestamp": str(int(now.timestamp())), "type": "text", "text": {"body": content}}])).encode()
    message, = read_meta_event(body, meta_signature(body))["messages"]
    if message["from"] != sender:
        frappe.throw("The incoming fixture does not match this recipient.")
    doc = frappe.get_doc({"doctype": "UC Provider Event", "event_key": key, "lead": lead, "provider_account": ep.provider_account, "channel": "WhatsApp", "event_type": "Incoming", "content": message["text"]["body"], "provider_object_id": message["id"], "payload_hash": digest, "occurred_at": now, "processing_state": "Processed"}).insert(ignore_permissions=True)
    frappe.db.set_value("UC Endpoint", endpoint, "last_customer_message_at", now)
    # A reply does not grant or restore consent. An explicit stop revokes it.
    if content.strip().casefold() in {"stop", "unsubscribe", "opt out"}:
        record_consent(lead, "WhatsApp", "Revoke", "Simulated inbound opt-out: " + content, "inbound-" + doc.name, source="WhatsApp opt-out", recipient=endpoint)
    notify("Incoming WhatsApp message", "CRM Lead", lead, [lead_owner(lead)], source=doc.name)
    lead_changed(lead)
    return {"name": doc.name}


@frappe.whitelist()
def communication_log(channel=None):
    require_staff()
    filters = {"channel": channel} if channel in CHANNELS else {"channel": ["in", ["WhatsApp", "SMS"]]} if channel == "Messages" else {}
    rows = frappe.get_list("UC Outbox", filters=filters, fields=["name", "lead", "channel", "content", "state", "reason", "creation", "crm_call_log", "scenario"], order_by="creation desc, name desc", limit_page_length=100)
    for row in rows:
        row["lead_name"] = frappe.db.get_value("CRM Lead", row.lead, "lead_name")
    return rows


@frappe.whitelist()
def provider_health():
    from university_communications.diagnostics import health

    return [{**account, "actual_cost": None} for account in health()["accounts"]]


@frappe.whitelist(methods=["POST"])
def set_provider_enabled(name, enabled):
    """Enable or disable a provider account.

    :param name: Provider account record ID from Integration diagnostics.
    :example name: "UC-PROVIDER-DEMO-0001"
    """
    require_manager()
    doc = frappe.get_doc("UC Provider Account", name)
    if doc.provider != "Dummy":
        frappe.throw("Only dummy providers are supported.")
    doc.enabled = cint(enabled)
    doc.save()
    audit("Provider enabled" if doc.enabled else "Provider paused", target=name)
    return {"name": name, "enabled": doc.enabled}
