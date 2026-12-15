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


def eligibility(endpoint_name, *, actor=None, template=None, operation="Template", expires_at=None):
    endpoint = frappe.get_doc("UC Endpoint", endpoint_name)
    return decision(endpoint, actor=actor, template=template, operation=operation, expires_at=expires_at)[1]


def reply_deadline(endpoint):
    return (get_datetime(endpoint.last_customer_message_at) + timedelta(hours=24)
            if endpoint.last_customer_message_at else None)


def reply_decision(channel, ends, now):
    if channel != "WhatsApp":
        return "CHANNEL_UNSUPPORTED", "Free-form replies are only available for WhatsApp."
    if not ends or ends <= now:
        return "WINDOW_CLOSED", "The reply window is closed. Choose an approved template."
    return None, None


def decision(endpoint, *, actor=None, template=None, operation="Template", expires_at=None, now=None, locked=False):
    now = now or now_datetime()
    if not simulation_enabled():
        return "PROVIDER_PAUSED", DISABLED
    if actor and (not frappe.db.get_value("User", actor, "enabled")
                  or not can_access_lead(endpoint.lead, actor, for_update=locked)):
        return "ACCESS_CHANGED", "The requesting counsellor no longer has access to this enquiry."
    if endpoint.mapping_status == "Superseded":
        return "RECIPIENT_CHANGED", "The channel recipient changed."
    if endpoint.mapping_status != "Verified":
        return "UNVERIFIED_ENDPOINT", "The intended recipient needs identity review."
    account = frappe.get_doc("UC Provider Account", endpoint.provider_account)
    if not account.enabled or account.provider != "Dummy":
        return "PROVIDER_PAUSED", "This channel is paused or is not a supported dummy provider."
    if expires_at and get_datetime(expires_at) <= now:
        return "STALE_POLICY", "This request has expired."
    if frappe.db.get_value("UC Suppression", {"endpoint": endpoint.name, "active": 1}, for_update=locked):
        return "OPTED_OUT", "Contact is paused because this recipient opted out."
    latest = frappe.db.get_value("UC Consent Event", {"endpoint": endpoint.name, "purpose": "Admissions updates"},
                                 "action", order_by="creation desc, name desc", for_update=locked)
    if latest != "Grant":
        return "NO_CONSENT", "Record consent for admissions updates before contacting this recipient."
    if operation == "Reply":
        return reply_decision(endpoint.channel, reply_deadline(endpoint), now)
    if operation == "Template":
        if not template:
            return "TEMPLATE_UNAVAILABLE", "Choose an approved template."
        if template.approval_status != "Approved" or template.provider_account != endpoint.provider_account or template.channel != endpoint.channel:
            return "TEMPLATE_UNAVAILABLE", "Choose an approved template for this channel and account."
        if endpoint.channel == "SMS" and not all(template.get(k) for k in ("dlt_pe_id", "dlt_header", "dlt_content_id")):
            return "TEMPLATE_UNAVAILABLE", "The SMS template is missing its dummy DLT mapping."
    return None, None


def audit(action, *, lead=None, target=None, reason="", subject_user=None, before_value=None, after_value=None):
    return frappe.get_doc({
        "doctype": "UC Access Audit", "audit_key": frappe.generate_hash(length=32),
        "actor": frappe.session.user, "lead": lead, "action": action, "target_name": target,
        "occurred_at": now_datetime(), "reason": reason, "subject_user": subject_user,
        "before_value": before_value, "after_value": after_value,
    }).insert(ignore_permissions=True)
