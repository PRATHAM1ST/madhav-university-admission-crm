from datetime import timedelta
import frappe
from frappe.utils import get_datetime, now_datetime
from university_communications.demo import DISABLED, simulation_enabled
from university_communications.domain import fingerprint
from university_communications.permissions import can_access_lead


def template_fingerprint(template):
    fields = {k: template.get(k) for k in ("name", "body", "revision", "provider_account", "channel", "language", "purpose", "dlt_pe_id", "dlt_header", "dlt_content_id")}
    fields.update({k: template.get(k) for k in ("header_text", "footer_text", "quick_reply_buttons") if template.get(k)})
    return fingerprint(fields)


def current_endpoint(lead, channel):
    return frappe.db.get_value("UC Endpoint", {"lead": lead, "channel": channel,
                               "mapping_status": ["!=", "Superseded"]}, "name", order_by="creation desc, name desc")


def endpoint_for(lead, channel):
    name = current_endpoint(lead, channel)
    return name if name and frappe.db.get_value("UC Endpoint", name, "mapping_status") == "Verified" else None


def has_contact_consent(endpoint_name):
    if frappe.db.exists("UC Suppression", {"endpoint": endpoint_name, "active": 1}):
        return False
    evidence = frappe.get_all("UC Consent Event", filters={"endpoint": endpoint_name, "purpose": "Admissions updates"}, fields=["action"], order_by="creation desc, name desc", limit=1)
    return bool(evidence and evidence[0].action == "Grant")


def eligibility(endpoint_name, *, actor=None, template=None, operation="Template", expires_at=None):
    if not simulation_enabled():
        return DISABLED
    endpoint = frappe.get_doc("UC Endpoint", endpoint_name)
    if actor and (not frappe.db.get_value("User", actor, "enabled") or not can_access_lead(endpoint.lead, actor)):
        return "The requesting counsellor no longer has access to this enquiry."
    if endpoint.mapping_status != "Verified":
        return "The intended recipient needs identity review."
    account = frappe.get_doc("UC Provider Account", endpoint.provider_account)
    if not account.enabled or account.provider != "Dummy":
        return "This channel is paused or is not a supported dummy provider."
    if expires_at and get_datetime(expires_at) <= now_datetime():
        return "This request has expired."
    if frappe.db.exists("UC Suppression", {"endpoint": endpoint.name, "active": 1}):
        return "Contact is paused: this recipient has opted out."
    if not has_contact_consent(endpoint.name):
        return "Record consent for admissions updates before contacting this recipient."
    if operation == "Reply":
        if endpoint.channel != "WhatsApp":
            return "Free-form replies are only available for WhatsApp."
        if not endpoint.last_customer_message_at or get_datetime(endpoint.last_customer_message_at) + timedelta(hours=24) <= now_datetime():
            return "The reply window is closed. Choose an approved template."
    if operation == "Template":
        if not template:
            return "Choose an approved template."
        if template.approval_status != "Approved" or template.provider_account != endpoint.provider_account or template.channel != endpoint.channel:
            return "This template is not approved for the selected channel and account."
        if endpoint.channel == "SMS" and not all(template.get(k) for k in ("dlt_pe_id", "dlt_header", "dlt_content_id")):
            return "The SMS template is missing its dummy DLT mapping."
    return None


def audit(action, *, lead=None, target=None, reason="", subject_user=None, before_value=None, after_value=None):
    return frappe.get_doc({
        "doctype": "UC Access Audit", "audit_key": frappe.generate_hash(length=32),
        "actor": frappe.session.user, "lead": lead, "action": action, "target_name": target,
        "occurred_at": now_datetime(), "reason": reason, "subject_user": subject_user,
        "before_value": before_value, "after_value": after_value,
    }).insert(ignore_permissions=True)
