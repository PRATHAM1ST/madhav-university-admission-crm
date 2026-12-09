import frappe
from frappe.utils import now_datetime
from university_communications.api import lock
from university_communications.domain import fingerprint, project_status


def apply_receipt(name, status, event_key):
    lock("UC Outbox", name)
    doc = frappe.get_doc("UC Outbox", name)
    if frappe.db.get_value("UC Provider Account", doc.provider_account, "provider") != "Dummy":
        frappe.throw("Only dummy receipts are supported by this release.")
    key = fingerprint({"account": doc.provider_account, "event_key": event_key})
    digest = fingerprint({"outbox": name, "status": status})
    old = frappe.db.get_value("UC Provider Event", {"event_key": key}, ["name", "payload_hash"], as_dict=True)
    if old:
        if old.payload_hash != digest:
            frappe.throw("This event key has already been used for a different receipt.")
        return {"name": name, "state": doc.state, "duplicate": True}
    if doc.state in {"Queued", "Dispatching", "Suppressed", "Cancelled"}:
        frappe.throw("This request has not been submitted to the simulator.")
    try:
        next_state = project_status(doc.state, status, doc.channel)
    except ValueError as exc:
        frappe.throw(str(exc))
    frappe.get_doc({"doctype": "UC Provider Event", "event_key": key, "lead": doc.lead, "outbox": name, "provider_account": doc.provider_account, "channel": doc.channel, "event_type": "Status", "normalized_status": status, "payload_hash": digest, "occurred_at": now_datetime(), "processing_state": "Processed"}).insert(ignore_permissions=True)
    frappe.db.set_value("UC Outbox", name, {"state": next_state, "reason": "Simulated receipt: " + status})
    if doc.crm_call_log and next_state in {"Completed", "Failed", "Ringing"}:
        values = {"status": next_state}
        if next_state in {"Completed", "Failed"}:
            values.update({"end_time": now_datetime(), "duration": 0})
        frappe.db.set_value("CRM Call Log", doc.crm_call_log, values)
    return {"name": name, "state": next_state, "duplicate": False}


def emit_dummy_receipt(name):
    doc = frappe.get_doc("UC Outbox", name)
    if doc.state == "Accepted" and doc.scenario == "Success":
        apply_receipt(name, "Completed" if doc.channel == "Voice" else "Delivered", "auto-receipt:" + name)
