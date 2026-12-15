"""Recipient verification and channel-specific consent views."""
import frappe
from frappe.utils import now_datetime

from university_communications.api import checked_text
from university_communications.domain import CHANNELS, fingerprint, normalize_phone
from university_communications.permissions import is_manager, require_lead, require_manager
from university_communications.policy import audit, current_endpoint, decision, reply_deadline, reply_decision
from university_communications.notifications import lead_changed, lead_owner, notify

PURPOSE = "Admissions updates"
ENDPOINT_FIELDS = ["name", "channel", "phone_e164", "mapping_status", "verification_evidence", "verified_at",
                   "verified_by", "last_customer_message_at", "lead", "provider_account"]


def capability(code, reason):
    return {"allowed": code is None, "reason_code": code, "reason": reason}


def summaries(lead):
    rows = frappe.get_list("UC Endpoint", filters={"lead": lead, "mapping_status": ["!=", "Superseded"]},
                           fields=ENDPOINT_FIELDS, order_by="creation desc, name desc", limit_page_length=20)
    channels = {}
    for endpoint in rows:
        if endpoint.channel in channels:
            continue
        evidence = frappe.get_all("UC Consent Event", filters={"endpoint": endpoint.name, "purpose": PURPOSE},
                                  fields=["action", "evidence", "occurred_at", "recorded_by", "consent_source"],
                                  order_by="creation desc, name desc", limit=1)
        latest = evidence[0] if evidence else None
        suppressed = frappe.db.exists("UC Suppression", {"endpoint": endpoint.name, "active": 1})
        verified = endpoint.mapping_status == "Verified"
        if latest and latest.action == "Revoke":
            state = "Revoked"
        elif suppressed:
            state = "Suppressed"
        elif not verified:
            state = "Pending verification"
        else:
            state = "Granted" if latest and latest.action == "Grant" else "Not granted"
        now = now_datetime()
        ends = reply_deadline(endpoint)
        base = capability(*decision(endpoint, actor=frappe.session.user, operation="Call", now=now))
        reply = capability(*reply_decision(endpoint.channel, ends, now)) if base["allowed"] else base
        endpoint.update({
            "consent_state": state, "consent": latest, "purpose": PURPOSE,
            "blocked_reason": base["reason"],
            "has_consent": state == "Granted",
            "reply_window_open": bool(ends and ends > now), "reply_window_ends": ends,
            "reply_window_remaining_ms": max(0, int((ends - now).total_seconds() * 1000)) if ends else 0,
            "operations": {"template": base, "text": reply, "attachment": reply, "reaction": reply}
            if endpoint.channel != "Voice" else {"call": base},
            "can_correct": is_manager(),
        })
        endpoint.pop("lead")
        channels[endpoint.channel] = endpoint
    return list(channels.values())


@frappe.whitelist()
def history(lead, channel):
    require_lead(lead)
    if channel not in CHANNELS:
        frappe.throw("Choose a communication channel.")
    return frappe.db.sql("""
        select event.name, event.action, event.purpose, event.consent_source, event.evidence,
               event.occurred_at, event.recorded_by, endpoint.phone_e164
        from `tabUC Consent Event` event
        join `tabUC Endpoint` endpoint on endpoint.name=event.endpoint
        where event.lead=%s and event.channel=%s
        order by event.creation desc, event.name desc
        limit 100
    """, (lead, channel), as_dict=True)


@frappe.whitelist(methods=["POST"])
def verify_recipient(lead, endpoint, evidence):
    require_lead(lead, write=True, for_update=True)
    doc = frappe.get_doc("UC Endpoint", endpoint, for_update=True)
    if doc.lead != lead or doc.name != current_endpoint(lead, doc.channel):
        frappe.throw("Open the current recipient before verifying it.", frappe.PermissionError)
    evidence = checked_text(evidence, "Recipient verification evidence", 1000)
    frappe.db.set_value("UC Endpoint", doc.name, {"mapping_status": "Verified", "verification_evidence": evidence,
                        "verified_at": now_datetime(), "verified_by": frappe.session.user})
    audit("Recipient verified", lead=lead, target=doc.name, reason=evidence)
    lead_changed(lead)
    return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def correct_recipient(lead, channel, endpoint, phone, evidence):
    require_manager()
    require_lead(lead, write=True, for_update=True)
    if channel not in CHANNELS or endpoint != current_endpoint(lead, channel):
        frappe.throw("Open the current recipient before correcting it.")
    try:
        phone = normalize_phone(phone)
    except ValueError as exc:
        frappe.throw(str(exc))
    evidence = checked_text(evidence, "Correction reason", 1000)
    doc = frappe.get_doc("UC Endpoint", endpoint, for_update=True)
    if doc.phone_e164 == phone:
        return {"name": endpoint}
    frappe.db.set_value("UC Endpoint", endpoint, "mapping_status", "Superseded")
    frappe.db.sql("""
        update `tabUC Outbox` set state='Suppressed', reason=%s where endpoint=%s and state='Queued'
    """, ("The recipient number changed before dispatch.", endpoint))
    recipient = frappe.get_doc({
        "doctype": "UC Endpoint", "identity_key": fingerprint({"previous": endpoint, "phone": phone}),
        "lead": lead, "provider_account": doc.provider_account, "channel": channel,
        "identity_type": "E164", "external_identity": phone, "phone_e164": phone, "mapping_status": "Review",
    }).insert(ignore_permissions=True)
    audit("Recipient corrected", lead=lead, target=recipient.name, reason=evidence)
    notify(f"{channel} recipient needs verification", "CRM Lead", lead, [lead_owner(lead)], source=recipient.name)
    lead_changed(lead)
    return {"name": recipient.name}
