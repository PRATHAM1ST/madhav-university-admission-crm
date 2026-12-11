import json
import uuid
import frappe
from frappe.utils import now_datetime
from university_communications.api import checked_text, lock, parse, queue_intent
from university_communications.domain import fingerprint
from university_communications.permissions import require_manager, require_lead
from university_communications.policy import audit, eligibility, endpoint_for, template_fingerprint


@frappe.whitelist()
def list_campaigns():
    require_manager()
    return frappe.get_list("UC Campaign", fields=["name", "title", "state", "template", "eligible_count", "excluded_count", "created_by", "approved_by", "creation"], order_by="creation desc, name desc", limit_page_length=100)


@frappe.whitelist(methods=["POST"])
def save_campaign(title, template, leads, name=None):
    require_manager()
    title = checked_text(title, "Campaign title", 140)
    leads = parse(leads)
    if not isinstance(leads, list) or not leads or len(leads) > 200 or any(not isinstance(x, str) for x in leads):
        frappe.throw("Select between 1 and 200 leads.")
    leads = sorted(set(leads))
    for lead in leads:
        require_lead(lead)
    tpl = frappe.get_doc("UC Template", template)
    if tpl.channel not in {"WhatsApp", "SMS"}:
        frappe.throw("Campaigns only support WhatsApp and SMS templates.")
    if name:
        lock("UC Campaign", name)
        doc = frappe.get_doc("UC Campaign", name)
        if doc.state in {"Queued", "Stopped"}:
            frappe.throw("Create a new draft to change a dispatched campaign.")
    else:
        doc = frappe.get_doc({"doctype": "UC Campaign", "campaign_key": str(uuid.uuid4()), "created_by": frappe.session.user})
    doc.update({"title": title, "template": template, "audience_json": json.dumps(leads), "state": "Draft", "approved_by": None, "approved_at": None, "audience_snapshot_hash": None, "template_hash": None, "eligible_count": 0, "excluded_count": 0})
    doc.save(ignore_permissions=True)
    return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def preview_campaign(name):
    require_manager()
    lock("UC Campaign", name)
    doc = frappe.get_doc("UC Campaign", name)
    if doc.state in {"Queued", "Stopped"}:
        frappe.throw("This campaign has already been dispatched.")
    tpl = frappe.get_doc("UC Template", doc.template)
    leads = parse(doc.audience_json)
    preview = []
    for lead in leads:
        require_lead(lead)
        endpoint = endpoint_for(lead, tpl.channel)
        error = eligibility(endpoint, actor=frappe.session.user, template=tpl) if endpoint else "No verified recipient."
        preview.append({"lead": lead, "endpoint": endpoint, "eligibility_state": "Suppressed" if error else "Eligible", "decision_reason": error or "Eligible for simulation"})
    doc.template_hash = template_fingerprint(tpl)
    doc.audience_snapshot_hash = fingerprint({"audience": preview, "template": doc.template_hash})
    doc.eligible_count = sum(x["eligibility_state"] == "Eligible" for x in preview)
    doc.excluded_count = len(preview) - doc.eligible_count
    doc.state = "Preview"
    doc.approved_by = None
    doc.approved_at = None
    doc.save(ignore_permissions=True)
    # Only replace recipients before dispatch; unique keys prevent duplicates.
    frappe.db.delete("UC Campaign Recipient", {"campaign": name})
    for row in preview:
        frappe.get_doc({"doctype": "UC Campaign Recipient", "recipient_key": fingerprint({"campaign": name, "lead": row["lead"]}), "campaign": name, **row}).insert(ignore_permissions=True)
    items = [{**row, "lead_name": frappe.db.get_value("CRM Lead", row["lead"], "lead_name")} for row in preview]
    return {"name": name, "items": items, "eligible_count": doc.eligible_count, "excluded_count": doc.excluded_count, "body": tpl.body, "snapshot_hash": doc.audience_snapshot_hash, "cost": None}


@frappe.whitelist(methods=["POST"])
def approve_campaign(name, snapshot_hash):
    require_manager()
    lock("UC Campaign", name)
    doc = frappe.get_doc("UC Campaign", name)
    if doc.created_by == frappe.session.user:
        frappe.throw("A different admissions manager must approve this campaign.")
    if doc.state != "Preview" or doc.audience_snapshot_hash != snapshot_hash or not doc.eligible_count:
        frappe.throw("Preview the current audience before approving this campaign.")
    tpl = frappe.get_doc("UC Template", doc.template)
    if template_fingerprint(tpl) != doc.template_hash or tpl.approval_status != "Approved":
        frappe.throw("The template changed. Generate a new preview.")
    doc.update({"state": "Approved", "approved_by": frappe.session.user, "approved_at": now_datetime()})
    doc.save(ignore_permissions=True)
    audit("Campaign approved", target=name, reason=snapshot_hash)
    return {"name": name, "state": "Approved"}


@frappe.whitelist(methods=["POST"])
def dispatch_campaign(name):
    require_manager()
    lock("UC Campaign", name)
    doc = frappe.get_doc("UC Campaign", name)
    if doc.state == "Queued":
        return {"name": name, "state": "Queued"}
    if doc.state != "Approved":
        frappe.throw("This campaign requires approval before dispatch.")
    tpl = frappe.get_doc("UC Template", doc.template)
    if template_fingerprint(tpl) != doc.template_hash or tpl.approval_status != "Approved":
        frappe.throw("The approved template changed. Preview and approve again.")
    # Every recipient is durable in the same transaction; publish only after commit.
    recipients = frappe.get_all("UC Campaign Recipient", filters={"campaign": name, "eligibility_state": "Eligible"}, fields=["name", "lead", "endpoint"], order_by="endpoint asc")
    for recipient in recipients:
        require_lead(recipient.lead)
        lock("UC Endpoint", recipient.endpoint)
        error = eligibility(recipient.endpoint, actor=frappe.session.user, template=tpl)
        if error:
            frappe.db.set_value("UC Campaign Recipient", recipient.name, {"eligibility_state": "Suppressed", "decision_reason": error})
            continue
        result = queue_intent(recipient.lead, tpl.channel, "campaign:" + recipient.name, template=tpl.name, campaign=name)
        frappe.db.set_value("UC Campaign Recipient", recipient.name, "outbox", result["name"])
    doc.state = "Queued"
    doc.save(ignore_permissions=True)
    audit("Campaign queued", target=name)
    return {"name": name, "state": "Queued"}


@frappe.whitelist(methods=["POST"])
def stop_campaign(name):
    require_manager()
    lock("UC Campaign", name)
    doc = frappe.get_doc("UC Campaign", name)
    doc.state = "Stopped"
    doc.save(ignore_permissions=True)
    frappe.db.sql("update `tabUC Outbox` set state='Cancelled', reason='Campaign stopped before dispatch' where campaign=%s and state='Queued'", (name,))
    audit("Campaign stopped", target=name)
    return {"name": name, "state": "Stopped"}
