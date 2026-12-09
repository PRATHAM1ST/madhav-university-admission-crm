"""Opt-in, repeatable fictional data for the local development site only."""
import os
from datetime import timedelta
import frappe
from frappe.utils import now_datetime
from university_communications.api import create_endpoints, record_consent
from university_communications.domain import fingerprint
from university_communications.install import seed_configuration


def seed_demo():
    if not frappe.conf.get("uc_demo_enabled"):
        frappe.throw("Enable uc_demo_enabled only on a development site before seeding.")
    password = os.environ.get("UC_DEMO_PASSWORD")
    if not password:
        frappe.throw("UC_DEMO_PASSWORD is required to create demo users.")
    frappe.set_user("Administrator")
    frappe.db.set_single_value("System Settings", "time_zone", "Asia/Kolkata")
    frappe.db.set_single_value("System Settings", "setup_complete", 1)
    frappe.db.set_single_value("System Settings", "country", "India")
    seed_configuration()
    for email, first, last, role, crm_role in [
        ("counsellor@example.test", "Neha", "Shah", "Admissions Counsellor", "Sales User"),
        ("manager@example.test", "Arjun", "Rao", "Admissions Manager", "Sales Manager"),
        ("counsellor.two@example.test", "Riya", "Patel", "Admissions Counsellor", "Sales User"),
    ]:
        if not frappe.db.exists("User", email):
            user = frappe.get_doc({"doctype": "User", "email": email, "first_name": first, "last_name": last, "enabled": 1, "user_type": "System User", "send_welcome_email": 0, "new_password": password}).insert(ignore_permissions=True)
            user.add_roles(role, crm_role)
    rows = [
        ("Aanya", "Mehta", "B.Tech Computer Science", "Ahmedabad", "Interested", "High", "Website enquiry"),
        ("Rudra", "Patel", "BBA", "Surat", "New", "Normal", "Education fair"),
        ("Ishita", "Shah", "B.Sc Nursing", "Vadodara", "Contacted", "High", "Campus walk-in"),
        ("Kabir", "Trivedi", "MBA", "Rajkot", "Application", "Normal", "Referral"),
        ("Meera", "Joshi", "B.Des", "Udaipur", "Interested", "Normal", "Website enquiry"),
        ("Dev", "Sharma", "B.Pharm", "Jaipur", "New", "Normal", "Education fair"),
        ("Sara", "Khan", "B.Tech Computer Science", "Ajmer", "Application", "High", "Website enquiry"),
        ("Arnav", "Singh", "BBA", "Sirohi", "Contacted", "Normal", "Referral"),
        ("Nisha", "Verma", "B.Sc Nursing", "Jodhpur", "Admitted", "Normal", "Campus walk-in"),
        ("Vihaan", "Desai", "MBA", "Ahmedabad", "Not interested", "Normal", "Website enquiry"),
        ("Anika", "Rathore", "B.Des", "Udaipur", "New", "Normal", "Website enquiry"),
        ("Reyansh", "Jain", "B.Pharm", "Surat", "Interested", "High", "Education fair"),
    ]
    for i, (first, last, programme, city, stage, priority, source) in enumerate(rows):
        key = "admissions-demo-v1-" + str(i)
        if frappe.db.exists("CRM Lead", {"uc_source_key": key}):
            continue
        status = frappe.db.get_value("CRM Lead Status", {"lead_status": "New"}) or frappe.db.get_value("CRM Lead Status", {}, "name")
        doc = frappe.get_doc({"doctype": "CRM Lead", "first_name": first, "last_name": last, "email": first.lower() + "@example.test", "mobile_no": "+9100000000" + str(i).zfill(2), "lead_owner": "counsellor@example.test" if i < 10 else "counsellor.two@example.test", "status": status, "uc_programme": programme, "uc_cycle": "2027–28", "uc_city": city, "uc_stage": stage, "uc_priority": priority, "uc_source_label": source, "uc_source_key": key, "uc_is_demo": 1, "uc_next_follow_up": now_datetime() + timedelta(hours=i - 2) if i < 5 else None}).insert(ignore_permissions=True)
        create_endpoints(doc)
        for channel in ("WhatsApp", "SMS", "Voice"):
            record_consent(doc.name, channel, "Grant", "Fictional demonstration consent. Not evidence for contacting a real person.", "seed:" + key + ":" + channel)
        if i == 9:
            record_consent(doc.name, "WhatsApp", "Revoke", "Fictional applicant requested no further messages.", "seed-revoke:" + key)
        if i in (0, 2, 4):
            ep = frappe.db.get_value("UC Endpoint", {"lead": doc.name, "channel": "WhatsApp"})
            frappe.db.set_value("UC Endpoint", ep, "last_customer_message_at", now_datetime() - timedelta(hours=1))
            frappe.get_doc({"doctype": "UC Provider Event", "event_key": fingerprint({"seed": key}), "lead": doc.name, "provider_account": frappe.db.get_value("UC Endpoint", ep, "provider_account"), "channel": "WhatsApp", "event_type": "Incoming", "content": "Hi! Could you share the campus visit details? I would like to come with my parents.", "payload_hash": fingerprint({"seed": key}), "occurred_at": now_datetime() - timedelta(hours=1)}).insert(ignore_permissions=True)
        if i < 5:
            frappe.get_doc({"doctype": "ToDo", "allocated_to": doc.lead_owner, "description": "Discuss programme options and confirm the next step.", "reference_type": "CRM Lead", "reference_name": doc.name, "date": doc.uc_next_follow_up.date(), "status": "Open", "uc_follow_up": 1, "uc_due_at": doc.uc_next_follow_up}).insert(ignore_permissions=True)
    if not frappe.db.exists("UC Campaign", {"campaign_key": "demo-campus-visit"}):
        import json
        leads = frappe.get_all("CRM Lead", filters={"uc_is_demo": 1}, pluck="name", limit=12)
        frappe.get_doc({"doctype": "UC Campaign", "campaign_key": "demo-campus-visit", "title": "Campus discovery weekend", "template": frappe.db.get_value("UC Template", {"template_revision_key": "campus-visit-en-v1"}), "audience_json": json.dumps(leads), "state": "Draft", "created_by": "Administrator"}).insert(ignore_permissions=True)
    frappe.db.commit()
