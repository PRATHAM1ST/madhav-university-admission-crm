"""SQL is the durable queue; Redis only schedules execution."""
from datetime import timedelta
import frappe
from frappe.utils import now_datetime
from university_communications.api import lock, parse
from university_communications.exotel import request_for
from university_communications.knowledge import share_version, shareable_resource
from university_communications.policy import decision, template_fingerprint
from university_communications.providers import get_provider, meta_request
from university_communications.notifications import lead_changed, notify


def dispatch_intent(name):
    doc = frappe.get_doc("UC Outbox", name)
    if doc.campaign:
        lock("UC Campaign", doc.campaign)
    tpl = frappe.get_doc("UC Template", doc.template, for_update=True) if doc.template else None
    lock("CRM Lead", doc.lead)
    # Use current reads after acquiring the same lead and endpoint locks as command creation.
    ep = frappe.get_doc("UC Endpoint", doc.endpoint, for_update=True)
    doc = frappe.get_doc("UC Outbox", name, for_update=True)
    if doc.state != "Queued":
        return doc.state
    _, error = decision(ep, actor=doc.requested_by, template=tpl, operation=doc.operation, expires_at=doc.expires_at, locked=True)
    if tpl and template_fingerprint(tpl) != doc.template_hash:
        error = "The template revision changed after this request was queued."
    if doc.campaign:
        from university_communications.campaigns import delivery_error

        error = delivery_error(doc, tpl) or error
    if not error and doc.reference_resource:
        resource = shareable_resource(doc.reference_resource, for_update=True)
        if not resource or share_version(resource) != doc.reference_version:
            error = "The reference was changed or withdrawn after this message was queued."
    variables = {} if error else (parse(doc.variables_json) or {})
    attachment_info = variables.get("attachment") if doc.channel == "WhatsApp" else None
    attachment_data = None
    if not error and attachment_info:
        from university_communications.whatsapp_media import read_attachment
        try:
            details, attachment_data = read_attachment(doc.lead, attachment_info["file"])
            if details["sha256"] != attachment_info["sha256"]:
                error = "The attachment changed after this message was queued."
        except (frappe.DoesNotExistError, frappe.ValidationError, frappe.PermissionError):
            error = "The attachment is unavailable."
    if error:
        frappe.db.set_value("UC Outbox", name, {"state": "Suppressed", "reason": error})
        lead_changed(doc.lead, "communication", doc.requested_by)
        return "Suppressed"
    account = frappe.get_doc("UC Provider Account", doc.provider_account)
    try:
        provider = get_provider(account, frappe.conf.get("uc_mock_endpoints"))
    except (TypeError, ValueError):
        frappe.db.set_value("UC Outbox", name, {"state": "Suppressed", "reason": "Invalid simulation endpoint configuration."})
        return "Suppressed"
    attempt_number = (doc.attempt_count or 0) + 1
    attempt = frappe.get_doc({"doctype": "UC Dispatch Attempt", "attempt_key": f"{name}:{attempt_number}", "lead": doc.lead, "outbox": name, "provider_account": doc.provider_account, "attempt_number": attempt_number, "started_at": now_datetime(), "request_fingerprint": doc.payload_hash, "outcome": "Dispatching"}).insert(ignore_permissions=True)
    frappe.db.set_value("UC Outbox", name, {"state": "Dispatching", "attempt_count": attempt_number, "lease_until": now_datetime() + timedelta(minutes=2)})
    # The intent and attempt must survive a crash during provider submission.
    frappe.db.commit()
    ep = frappe.get_doc("UC Endpoint", doc.endpoint)
    agent = "+910000000001"
    if doc.channel == "Voice":
        from university_communications.calls import device_for
        agent = device_for(doc.requested_by)
    try:
        options = {"template": tpl.as_dict() if tpl else None, "variables": variables}
        media = ({**attachment_info, "id": provider.upload_media(attachment_data, attachment_info["mime"])}
                 if attachment_info else None)
        request = (meta_request(name, ep.phone_e164, variables.get("caption", doc.content), reply_to=variables.get("reply_to"),
                                reaction=variables.get("reaction"), media=media, **options)
                   if doc.channel == "WhatsApp" else request_for(doc.channel, name, ep.phone_e164, doc.content, agent=agent, **options))
        result = provider.dispatch(request, doc.scenario)
        state, provider_id, reason = result.state, result.provider_object_id, result.reason
    except Exception:
        state, provider_id, reason = "Unknown", None, "Dispatch interrupted. Reconcile this request before any new attempt."
        frappe.log_error(title="Admissions dummy dispatch failed")
    lock("UC Outbox", name)
    frappe.db.set_value("UC Dispatch Attempt", attempt.name, {"completed_at": now_datetime(), "outcome": state, "provider_object_id": provider_id, "reason": reason})
    frappe.db.set_value("UC Outbox", name, {"state": state, "provider_object_id": provider_id, "reason": reason, "lease_until": None})
    if doc.channel == "Voice":
        status = "Failed" if state == "Failed" else "Initiated"
        call = frappe.get_doc({
            "doctype": "CRM Call Log", "id": provider_id or "dummy-" + name,
            "from": agent, "to": ep.phone_e164, "type": "Outgoing",
            "status": status, "telephony_medium": "Exotel", "medium": "Admissions Connect dummy",
            "caller": doc.requested_by, "reference_doctype": "CRM Lead", "reference_docname": doc.lead,
            "start_time": now_datetime(), "end_time": now_datetime() if status == "Failed" else None,
        }).insert(ignore_permissions=True)
        frappe.db.set_value("UC Outbox", name, "crm_call_log", call.name)
        pending = state == "Accepted" and doc.scenario == "Connected"
        frappe.get_doc({
            "doctype": "UC Recording Asset", "lead": doc.lead, "crm_call_log": call.name,
            "provider_account": doc.provider_account, "state": "Pending" if pending else "Absent",
            "reason": "Synthetic playback pending." if pending else "No audio for this simulation.",
        }).insert(ignore_permissions=True)
    if state == "Accepted" and doc.scenario != "Delayed":
        frappe.enqueue("university_communications.events.emit_dummy_receipt", name=name, queue="short", enqueue_after_commit=True)
    if state in {"Failed", "Unknown"}:
        notify("Communication failed" if state == "Failed" else "Communication needs reconciliation",
               "CRM Lead", doc.lead, [doc.requested_by], source=name)
    lead_changed(doc.lead, "communication", doc.requested_by)
    return state


def sweep():
    """Recover missed queue publication, but never retry uncertain submissions."""
    stale = frappe.get_all("UC Outbox", filters={"state": "Dispatching", "lease_until": ["<", now_datetime()]}, pluck="name", limit=200)
    for name in stale:
        lock("UC Outbox", name)
        doc = frappe.get_doc("UC Outbox", name)
        if doc.state == "Dispatching" and doc.lease_until and doc.lease_until < now_datetime():
            frappe.db.set_value("UC Outbox", name, {"state": "Unknown", "reason": "Worker lease expired after submission began. Reconciliation required."})
    for name in frappe.get_all("UC Outbox", filters={"state": "Queued"}, pluck="name", limit=200):
        frappe.enqueue("university_communications.dispatch.dispatch_intent", name=name, queue="short", enqueue_after_commit=True)
    # A lost simulation receipt can be recreated deterministically without resending.
    for name in frappe.get_all("UC Outbox", filters={"state": ["in", ["Accepted", "Ringing", "Sent"]], "scenario": ["!=", "Delayed"]}, pluck="name", limit=200):
        frappe.enqueue("university_communications.events.emit_dummy_receipt", name=name, queue="short", enqueue_after_commit=True)
