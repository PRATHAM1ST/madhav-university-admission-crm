"""Fixtures for the founder walkthrough on the dedicated local Compose site."""

import frappe

from university_communications.demo import simulation_enabled


DEMO_SITE = "admissions.localhost"
FOUNDER_INTAKE = "admissions-demo-v1-12"
FOUNDER_HISTORY = "admissions-demo-v1-13"
COUNSELLOR_TWO = "counsellor.two@example.test"


def check_demo_site():
    if frappe.local.site != DEMO_SITE or not simulation_enabled():
        frappe.throw(f"This command is restricted to the enabled {DEMO_SITE} demo site.", frappe.PermissionError)


def seed_founder_reference():
    name = "demo-founder-computing-brochure"
    if frappe.db.exists("UC Reference Resource", name):
        return
    frappe.get_doc({
        "doctype": "UC Reference Resource", "title": "Computer Science sample brochure", "kind": "Brochure",
        "programme": frappe.db.get_value("UC Programme", {"title": "B.Tech Computer Science"}),
        "state": "Published", "shareable": 1,
        "body": "Fictional course overview covering programming, data structures, systems and a final-year project.",
        "share_text": (
            "Computer Science sample brochure\n\n"
            "Study areas · Programming, data structures, software projects and computing systems.\n"
            "Campus visit · Ask your counsellor about a computing lab tour.\n"
            "Application · Confirm current eligibility, documents and dates with the admissions office.\n\n"
            "Fictional demonstration brochure."
        ),
    }).insert(ignore_permissions=True, set_name=name)


def seed_founder_history():
    from university_communications.api import queue_intent, simulate_incoming
    from university_communications.calls import agent_has_call, simulate_inbound
    from university_communications.policy import eligibility, endpoint_for

    lead = frappe.db.get_value("CRM Lead", {"uc_source_key": FOUNDER_HISTORY, "uc_is_demo": 1},
                              ["name", "mobile_no", "lead_owner"], as_dict=True)
    if not lead or lead.lead_owner != COUNSELLOR_TWO:
        return
    endpoints = {channel: endpoint_for(lead.name, channel) for channel in ("WhatsApp", "SMS", "Voice")}
    endpoints = {channel: name for channel, name in endpoints.items()
                 if name and frappe.db.get_value("UC Endpoint", name, "phone_e164") == lead.mobile_no}
    for label, channel, template, scenario in (
        ("welcome", "WhatsApp", "enquiry-acknowledgement-en-v1", "Success"),
        ("reminder", "SMS", "follow-up-sms-en-v1", "Success"),
        ("rejected", "WhatsApp", "application-checklist-en-v1", "Rejected"),
        ("uncertain", "SMS", "application-sms-en-v1", "Timeout"),
        ("completed", "Voice", None, "Success"),
    ):
        template_name = frappe.db.get_value("UC Template", {"template_revision_key": template}) if template else None
        tpl = frappe.get_doc("UC Template", template_name) if template_name else None
        endpoint = endpoints.get(channel)
        operation = "Call" if channel == "Voice" else "Template"
        if channel == "Voice" and agent_has_call(COUNSELLOR_TWO):
            continue
        if endpoint and not eligibility(endpoint, actor=COUNSELLOR_TWO, template=tpl, operation=operation):
            queue_intent(lead.name, channel, f"founder-history:{label}", template=template_name, scenario=scenario,
                         operation=operation, actor=COUNSELLOR_TWO)
    if endpoints.get("WhatsApp") and frappe.db.get_value("UC Provider Account", {"account_key": "dummy-whatsapp"}, "enabled"):
        simulate_incoming(lead.name, "Thanks for the details. Can I arrange a campus visit?", "founder-history:reply")
    if endpoints.get("Voice") and frappe.db.get_value("UC Provider Account", {"account_key": "dummy-voice"}, "enabled"):
        simulate_inbound(lead.mobile_no, "founder-history:missed", "Missed")


def reset_demo(confirm=None):
    """Restore the dedicated founder intake fixture while preserving activity."""
    check_demo_site()
    if confirm != "restore-founder-intake":
        frappe.throw("Pass confirm=restore-founder-intake to restore the fictional founder intake enquiry.")
    frappe.set_user("Administrator")
    name = frappe.db.get_value("CRM Lead", {"uc_source_key": FOUNDER_INTAKE, "uc_is_demo": 1})
    if not name:
        frappe.throw("Run seed_demo first to create the founder intake enquiry.")
    lead = frappe.get_doc("CRM Lead", name, for_update=True)
    filters = {"lead": name, "state": ["in", ["Queued", "Dispatching", "Accepted", "Ringing", "In Progress", "Unknown"]]}
    if frappe.db.exists("UC Outbox", filters):
        frappe.throw("Finish or reconcile pending requests for the founder enquiry before restoring it.")
    if frappe.db.exists("CRM Call Log", {"reference_doctype": "CRM Lead", "reference_docname": name,
                                       "status": ["in", ["Ringing", "In Progress"]]}):
        frappe.throw("Finish the active founder call before restoring the enquiry.")
    if lead.lead_owner or lead.uc_stage != "New":
        lead.update({"lead_owner": None, "uc_stage": "New"})
        lead.save()
    return {"name": name, "stage": "New", "assigned_to": None}
