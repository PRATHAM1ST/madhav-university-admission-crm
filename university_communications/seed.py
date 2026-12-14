"""Opt-in, repeatable fictional data for the local development site only."""
import os
from datetime import timedelta
import frappe
from frappe.utils import now_datetime
from university_communications.api import create_endpoints, record_consent
from university_communications.domain import fingerprint
from university_communications.founder_demo import COUNSELLOR_TWO, check_demo_site, seed_founder_history, seed_founder_reference
from university_communications.install import seed_configuration


def seed_reference_library():
    programmes = [
        ("btech-cs", "B.Tech Computer Science", "B.Tech", "Computer Science",
         "Discuss programming, problem solving and the student's preferred computing interests."),
        ("bba", "BBA", "BBA", "Business Administration",
         "Ask whether the student is interested in business operations, marketing or entrepreneurship."),
        ("bsc-nursing", "B.Sc Nursing", "B.Sc", "Nursing",
         "Discuss the student's interest in healthcare and questions about academic and clinical preparation."),
        ("mba", "MBA", "MBA", "Business Administration",
         "Ask about career goals, prior study and areas of management the applicant wants to explore."),
        ("bdes", "B.Des", "B.Des", "Design",
         "Ask about creative interests, a portfolio and the kinds of design problems the applicant likes."),
        ("bpharm", "B.Pharm", "B.Pharm", "Pharmacy",
         "Ask about the applicant's interest in medicines, laboratory work and healthcare."),
    ]
    for key, title, degree, subject, overview in programmes:
        programme = "demo-" + key
        if not frappe.db.exists("UC Programme", programme):
            # If a manager already catalogued this title, use that entry.
            programme = frappe.db.get_value("UC Programme", {"title": title}) or programme
            if not frappe.db.exists("UC Programme", programme):
                frappe.get_doc({"doctype": "UC Programme", "title": title, "degree": degree,
                                "subject": subject, "overview": overview, "active": 1}).insert(
                                    ignore_permissions=True, set_name=programme)
        reference = "demo-guide-" + key
        if not frappe.db.exists("UC Reference Resource", reference):
            frappe.get_doc({
                "doctype": "UC Reference Resource", "title": f"{title} discussion guide",
                "programme": programme, "kind": "Programme details", "state": "Published", "shareable": 1,
                "body": f"{overview}\nConfirm eligibility, fees and deadlines against the current university prospectus.",
                "share_text": f"You asked about {title}. We can help you review the current programme information, entry requirements and next steps. Which detail would you like to check first?",
            }).insert(ignore_permissions=True, set_name=reference)
    common = [
        ("compare-programmes", "Can I compare two programmes?", "FAQ",
         "Compare subject interests, eligibility, the type of coursework and career goals. Ask which two programmes the applicant is considering.",
         "If you are considering two programmes, share both names here. We can help you compare the subject focus and work through your questions."),
        ("application-prep", "Getting ready to apply", "Admissions guide",
         "Ask which documents the student already has. Verify the official checklist for the selected programme and intake.",
         "Tell us the programme and intake you are applying for so we can confirm the current document checklist."),
        ("call-checklist", "Before you end the call", "Shared note",
         "Confirm the programme, the applicant’s remaining question and the next follow-up. Verify any promised fee or deadline before sharing it.",
         ""),
        ("eligibility", "Sample eligibility checklist", "Eligibility",
         "Fictional example. Ask about the previous qualification and subjects studied. Confirm programme-specific criteria for the relevant intake.",
         ""),
        ("fees", "Sample programme fee breakdown", "Fees",
         "Fictional example. Discuss tuition, a one-time admission charge and optional hostel fees separately. Confirm the current fee schedule before quoting amounts.",
         ""),
        ("scholarships", "Sample merit scholarship discussion", "Scholarships",
         "Fictional example. Ask about examination results and financial aid needs. Explain that awards depend on verified eligibility and available funding.",
         ""),
        ("brochure", "Sample admissions brochure", "Brochure",
         "Fictional example. Compare programme structure, student support, campus visits and career preparation. Use the published prospectus for current details.",
         ""),
        ("dates", "Sample intake milestones", "Important dates",
         "Fictional example. Track the application deadline, document verification, counselling appointment and acceptance deadline separately.",
         ""),
        ("quick-confirm-programme", "Confirm programme and intake", "Quick reply",
         "Reusable fictional demo reply for an applicant who asked for programme information.",
         "Thanks for reaching out. Which programme and intake are you considering? I’ll help you check the next steps."),
        ("quick-callback-window", "Ask for a callback window", "Quick reply",
         "Reusable fictional demo reply for arranging a follow-up call.",
         "Happy to talk through your questions. What day and time work for a quick admissions call?"),
    ]
    for key, title, kind, body, message in common:
        name = "demo-" + key
        if not frappe.db.exists("UC Reference Resource", name):
            frappe.get_doc({
                "doctype": "UC Reference Resource", "title": title, "kind": kind, "body": body,
                "state": "Published", "shareable": int(bool(message)), "share_text": message,
            }).insert(ignore_permissions=True, set_name=name)


def seed_demo():
    check_demo_site()
    password = os.environ.get("UC_DEMO_PASSWORD")
    if not password:
        frappe.throw("UC_DEMO_PASSWORD is required to create demo users.")
    frappe.set_user("Administrator")
    frappe.db.set_single_value("System Settings", "time_zone", "Asia/Kolkata")
    frappe.db.set_single_value("System Settings", "setup_complete", 1)
    frappe.db.set_single_value("System Settings", "country", "India")
    seed_configuration()
    seed_reference_library()
    for email, first, last, role, crm_role in [
        ("counsellor@example.test", "Neha", "Shah", "Admissions Counsellor", "Sales User"),
        ("manager@example.test", "Arjun", "Rao", "Admissions Manager", "Sales Manager"),
        (COUNSELLOR_TWO, "Riya", "Patel", "Admissions Counsellor", "Sales User"),
        ("manager.two@example.test", "Leena", "Kapoor", "Admissions Manager", "Sales Manager"),
    ]:
        if not frappe.db.exists("User", email):
            user = frappe.get_doc({"doctype": "User", "email": email, "first_name": first, "last_name": last, "enabled": 1, "user_type": "System User", "send_welcome_email": 0, "new_password": password}).insert(ignore_permissions=True)
            user.add_roles(role, crm_role)
        if role == "Admissions Counsellor" and not frappe.db.get_value("User", email, "uc_admissions_designation"):
            designation = "Senior Counsellor" if email == "counsellor@example.test" else "Admissions Counsellor"
            frappe.db.set_value("User", email, "uc_admissions_designation", designation)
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
        ("Tara", "Joshi", "B.Tech Computer Science", "Udaipur", "New", "High", "Website enquiry"),
        ("Ojas", "Das", "BBA", "Surat", "Contacted", "Normal", "Education fair"),
        ("Avni", "Sen", "B.Sc Nursing", "Sirohi", "Application Submitted", "High", "Referral"),
        ("Nila", "Dutta", "MBA", "Jodhpur", "New", "Normal", "Campus walk-in"),
    ]
    for i, (first, last, programme, city, stage, priority, source) in enumerate(rows):
        key = "admissions-demo-v1-" + str(i)
        if frappe.db.exists("CRM Lead", {"uc_source_key": key}):
            continue
        status = frappe.db.get_value("CRM Lead Status", {"lead_status": "New"}) or frappe.db.get_value("CRM Lead Status", {}, "name")
        owner = "counsellor@example.test" if i < 10 else COUNSELLOR_TWO
        doc = frappe.get_doc({
            "doctype": "CRM Lead", "first_name": first, "last_name": last,
            "email": first.lower() + "@example.test", "mobile_no": "+9100000000" + str(i).zfill(2),
            "lead_owner": None if i in (12, 15) else owner, "status": status,
            "uc_programme": programme, "uc_cycle": "2028–29" if i in (13, 15) else "2027–28",
            "uc_city": city, "uc_stage": stage, "uc_lost_reason": "Timing" if stage == "Not interested" else None,
            "uc_priority": priority, "uc_source_label": source, "uc_source_key": key, "uc_is_demo": 1,
            "uc_next_follow_up": now_datetime() + timedelta(hours=i - 2) if i < 5 else None,
        })
        if i in (12, 14):
            doc.update({"uc_guardian_role": "Parent" if i == 12 else "Guardian",
                        "uc_guardian_name": "Kiran Joshi" if i == 12 else "Mira Sen",
                        "uc_guardian_phone": "+9100000001" + str(i)})
        doc.insert(ignore_permissions=True)
        create_endpoints(doc, verified_fixture=True)
        for channel in ("WhatsApp", "SMS", "Voice"):
            record_consent(doc.name, channel, "Grant", "Fictional demonstration consent. Not evidence for contacting a real person.", "seed:" + key + ":" + channel, source="Demo enrolment")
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
        leads = frappe.get_all("CRM Lead", filters={"uc_is_demo": 1, "uc_source_key": ["in", [f"admissions-demo-v1-{i}" for i in range(len(rows))]]},
                               pluck="name", order_by="uc_source_key asc")
        frappe.get_doc({"doctype": "UC Campaign", "campaign_key": "demo-campus-visit", "title": "Campus discovery weekend", "template": frappe.db.get_value("UC Template", {"template_revision_key": "campus-visit-en-v1"}), "audience_json": json.dumps(leads), "state": "Draft", "created_by": "Administrator"}).insert(ignore_permissions=True)
    seed_founder_reference()
    seed_founder_history()
    frappe.db.commit()
