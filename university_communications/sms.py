"""Template previews, history and proven-safe retries for Exotel SMS."""
import frappe
from frappe.utils import cint

from university_communications.api import queue_intent, render_for_lead, sms_preview_key
from university_communications.domain import sms_segments
from university_communications.permissions import require_lead
from university_communications.policy import endpoint_for, template_fingerprint

PAISE_PER_SEGMENT = 20


@frappe.whitelist()
def preview(lead, template):
    applicant = require_lead(lead)
    endpoint = frappe.db.get_value("UC Endpoint", endpoint_for(lead, "SMS") or "", ["name", "provider_account", "phone_e164"], as_dict=True)
    doc = frappe.get_doc("UC Template", template)
    doc.check_permission("read")
    if (not endpoint or doc.channel != "SMS" or doc.approval_status != "Approved"
            or doc.provider_account != endpoint.provider_account or not all((doc.dlt_header, doc.dlt_pe_id, doc.dlt_content_id))):
        frappe.throw("Choose an approved SMS template for the verified SMS recipient.")
    content, variables = render_for_lead(doc, applicant)
    sizing = sms_segments(content)
    return {"recipient": endpoint.phone_e164, "endpoint": endpoint.name,
            "preview_key": sms_preview_key(doc, endpoint.name, content),
            "body": content, "variables": variables, "sender": doc.dlt_header,
            "entity": doc.dlt_pe_id, "template_id": doc.dlt_content_id, "characters": len(content), **sizing,
            "cost_paise": sizing["segments"] * PAISE_PER_SEGMENT}


@frappe.whitelist()
def history(lead, count=35):
    require_lead(lead)
    count = min(200, max(35, cint(count)))
    rows = frappe.get_list("UC Outbox", filters={"lead": lead, "channel": "SMS"}, fields=[
        "name", "creation", "content", "state", "reason", "requested_by", "sms_segments", "sms_encoding",
    ], order_by="creation desc, name desc", limit_page_length=count + 1)
    failed = [row.name for row in rows if row.state == "Failed" and row.requested_by == frappe.session.user]
    rejected = set(frappe.get_all("UC Dispatch Attempt", filters={
        "outbox": ["in", failed], "outcome": "Failed", "provider_object_id": ["is", "not set"],
    }, pluck="outbox")) if failed else set()
    for row in rows:
        row["can_retry"] = row.name in rejected
    return {"items": rows[:count], "has_more": len(rows) > count and count < 200}


@frappe.whitelist(methods=["POST"])
def retry(name):
    doc = frappe.get_doc("UC Outbox", name)
    require_lead(doc.lead, write=True)
    if (doc.channel != "SMS" or doc.requested_by != frappe.session.user or doc.state != "Failed" or doc.provider_object_id
            or not frappe.db.exists("UC Dispatch Attempt", {"outbox": name, "outcome": "Failed", "provider_object_id": ["is", "not set"]})):
        frappe.throw("Only a confirmed, unaccepted SMS attempt can be retried.")
    if doc.endpoint != endpoint_for(doc.lead, "SMS"):
        frappe.throw("The SMS recipient changed. Preview a new message.")
    template = frappe.get_doc("UC Template", doc.template)
    if template_fingerprint(template) != doc.template_hash:
        frappe.throw("The template changed. Preview a new message.")
    return queue_intent(doc.lead, "SMS", "sms-retry:" + name, template=doc.template)
