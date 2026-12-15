import frappe
from frappe.utils import get_datetime, now_datetime
from university_communications.api import lock
from university_communications.demo import simulation_enabled
from university_communications.domain import VOICE_TERMINAL, fingerprint, project_status
from university_communications.providers import get_provider
from university_communications.notifications import lead_changed, notify


def apply_receipt(name, status, event_key, *, reconciliation=False):
    lock("UC Outbox", name)
    doc = frappe.get_doc("UC Outbox", name)
    if frappe.db.get_value("UC Provider Account", doc.provider_account, "provider") != "Dummy":
        frappe.throw("Only dummy receipts are supported by this release.")
    key = fingerprint({"account": doc.provider_account, "event_key": event_key if not reconciliation else f"reconcile:{event_key}"})
    digest = fingerprint({"outbox": name, "status": status})
    old = frappe.db.get_value("UC Provider Event", {"event_key": key}, ["name", "payload_hash"], as_dict=True)
    if old:
        if old.payload_hash != digest:
            frappe.throw("This event key has already been used for a different receipt.")
        return {"name": name, "state": doc.state, "duplicate": True}
    if doc.state in {"Queued", "Dispatching", "Suppressed", "Cancelled"}:
        frappe.throw("This request has not been submitted to the simulator.")
    if reconciliation and (doc.provider_object_id or doc.state != "Unknown"):
        frappe.throw("Only an unresolved submission without a provider ID can be reconciled manually.")
    try:
        next_state = project_status(doc.state, status, doc.channel)
    except ValueError as exc:
        frappe.throw(str(exc))
    frappe.get_doc({
        "doctype": "UC Provider Event", "event_key": key, "lead": doc.lead, "outbox": name,
        "provider_account": doc.provider_account, "channel": doc.channel,
        "event_type": "Reconciliation" if reconciliation else "Status",
        "normalized_status": status, "provider_object_id": doc.provider_object_id,
        "payload_hash": digest, "occurred_at": now_datetime(), "processing_state": "Processed",
    }).insert(ignore_permissions=True)
    if next_state == doc.state:
        return {"name": name, "state": next_state, "duplicate": False}
    reason = "Manager reconciliation" if reconciliation else "Simulated receipt"
    frappe.db.set_value("UC Outbox", name, {"state": next_state, "reason": f"{reason}: {status}"})
    if next_state == "Failed":
        notify("Communication failed", "CRM Lead", doc.lead, [doc.requested_by], source=name)
    lead_changed(doc.lead, "communication", doc.requested_by)
    if doc.channel == "Voice" and next_state in VOICE_TERMINAL:
        from university_communications.calls import schedule_waiting
        schedule_waiting()
    if doc.crm_call_log and next_state != "Accepted":
        values = {"status": next_state}
        occurred = now_datetime()
        if next_state == "In Progress":
            values["uc_connected_at"] = occurred
        if next_state in VOICE_TERMINAL:
            connected = frappe.db.get_value("CRM Call Log", doc.crm_call_log, "uc_connected_at")
            duration = min(86400, max(0, int((occurred - get_datetime(connected)).total_seconds()))) if connected else 0
            values.update({"end_time": occurred, "duration": duration})
            recording = frappe.db.get_value("UC Recording Asset", {"crm_call_log": doc.crm_call_log, "state": "Pending"})
            if recording:
                ready = next_state == "Completed" and connected
                frappe.db.set_value("UC Recording Asset", recording, {
                    "state": "Ready" if ready else "Absent",
                    "reason": "Synthetic playback sample." if ready else "The simulated call did not connect.",
                })
        frappe.db.set_value("CRM Call Log", doc.crm_call_log, values)
    return {"name": name, "state": next_state, "duplicate": False}


def emit_dummy_receipt(name):
    if not simulation_enabled():
        return
    lock("UC Outbox", name)
    doc = frappe.get_doc("UC Outbox", name)
    if doc.scenario == "Delayed" or doc.state not in {"Accepted", "Ringing", "Sent"}:
        return
    if doc.channel != "Voice":
        if doc.channel == "WhatsApp" and doc.state == "Accepted":
            apply_dummy_status(doc, "Sent")
        apply_dummy_status(doc, "Delivered")
        return
    apply_dummy_status(doc, "Ringing")
    result = {"Success": "Completed", "Connected": "In Progress", "Busy": "Busy", "No Answer": "No Answer"}
    apply_dummy_status(doc, result[doc.scenario])


def apply_dummy_status(doc, status, *, event_key=None):
    account = frappe.get_doc("UC Provider Account", doc.provider_account)
    provider = get_provider(account, frappe.conf.get("uc_mock_endpoints"))
    recipient = frappe.db.get_value("UC Endpoint", doc.endpoint, "phone_e164")
    payload, token = provider.receipt(doc.provider_object_id, doc.name, status, recipient=recipient,
                                      timestamp=int(now_datetime().timestamp()))
    state = provider.verify_receipt(payload, token, doc.provider_object_id, doc.name, recipient=recipient)
    return apply_receipt(doc.name, state, event_key or f"dummy:{doc.name}:{status}")
