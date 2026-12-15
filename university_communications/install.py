import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from university_communications.domain import LOST_REASONS, STAGES


def create_roles():
    for role in ("Admissions Counsellor", "Admissions Manager"):
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)


def after_install():
    create_roles()
    after_migrate()
    seed_configuration()


def after_migrate():
    create_custom_fields({"CRM Lead": [
        {"fieldname": "uc_admissions", "label": "Admissions", "fieldtype": "Section Break", "insert_after": "lead_owner"},
        {"fieldname": "uc_programme", "label": "Programme", "fieldtype": "Data", "insert_after": "uc_admissions"},
        {"fieldname": "uc_reference_programme", "label": "Catalogue programme", "fieldtype": "Link", "options": "UC Programme", "insert_after": "uc_programme", "read_only": 1},
        {"fieldname": "uc_cycle", "label": "Admission cycle", "fieldtype": "Data", "insert_after": "uc_programme"},
        {"fieldname": "uc_city", "label": "City", "fieldtype": "Data", "insert_after": "uc_cycle"},
        {"fieldname": "uc_stage", "label": "Admission stage", "fieldtype": "Select", "options": "\n".join(STAGES), "default": "New", "insert_after": "uc_city"},
        {"fieldname": "uc_lost_reason", "label": "Closed enquiry reason", "fieldtype": "Select", "options": "\n" + "\n".join(LOST_REASONS), "insert_after": "uc_stage"},
        {"fieldname": "uc_priority", "label": "Priority", "fieldtype": "Select", "options": "Normal\nHigh", "default": "Normal", "insert_after": "uc_stage"},
        {"fieldname": "uc_next_follow_up", "label": "Next follow-up", "fieldtype": "Datetime", "insert_after": "uc_priority"},
        {"fieldname": "uc_source_key", "label": "Intake identity", "fieldtype": "Data", "unique": 1, "read_only": 1, "insert_after": "uc_next_follow_up"},
        {"fieldname": "uc_source_label", "label": "Enquiry source", "fieldtype": "Data", "insert_after": "uc_source_key"},
        {"fieldname": "uc_is_demo", "label": "Fictional demo record", "fieldtype": "Check", "read_only": 1, "insert_after": "uc_source_label"},
        {"fieldname": "uc_campus", "label": "Preferred campus", "fieldtype": "Data", "insert_after": "uc_city"},
        {"fieldname": "uc_previous_institution", "label": "Previous institution", "fieldtype": "Data", "insert_after": "uc_campus"},
        {"fieldname": "uc_qualification", "label": "Qualification", "fieldtype": "Data", "insert_after": "uc_previous_institution"},
        {"fieldname": "uc_academic_background", "label": "Academic background", "fieldtype": "Small Text", "insert_after": "uc_qualification"},
        {"fieldname": "uc_academic_score", "label": "Academic score", "fieldtype": "Data", "insert_after": "uc_academic_background"},
        {"fieldname": "uc_guardian_role", "label": "Alternate contact role", "fieldtype": "Select", "options": "\nParent\nGuardian", "insert_after": "uc_academic_score"},
        {"fieldname": "uc_guardian_name", "label": "Alternate contact name", "fieldtype": "Data", "insert_after": "uc_guardian_role"},
        {"fieldname": "uc_guardian_phone", "label": "Alternate contact phone", "fieldtype": "Data", "insert_after": "uc_guardian_name"},
        {"fieldname": "uc_contact_preference", "label": "Communication preference", "fieldtype": "Select", "options": "\nWhatsApp\nSMS\nVoice", "insert_after": "uc_guardian_phone"},
        {"fieldname": "uc_scholarship_interest", "label": "Scholarship interest", "fieldtype": "Check", "insert_after": "uc_contact_preference"},
        {"fieldname": "uc_document_status", "label": "Document status", "fieldtype": "Select", "options": "\nPending\nReceived\nVerified", "insert_after": "uc_scholarship_interest"},
        {"fieldname": "uc_next_action", "label": "Next action", "fieldtype": "Data", "insert_after": "uc_document_status"},
    ], "ToDo": [
        {"fieldname": "uc_follow_up", "label": "Admissions follow-up", "fieldtype": "Check", "read_only": 1},
        {"fieldname": "uc_due_at", "label": "Admissions due time", "fieldtype": "Datetime", "read_only": 1},
        {"fieldname": "uc_task_kind", "label": "Admissions task type", "fieldtype": "Select", "options": "\nFollow-up\nCallback\nAppointment\nApplication deadline\nMissing documents", "read_only": 1},
        {"fieldname": "uc_completion_outcome", "label": "Admissions completion outcome", "fieldtype": "Small Text", "read_only": 1},
        {"fieldname": "uc_completed_by", "label": "Admissions follow-up completed by", "fieldtype": "Link", "options": "User", "read_only": 1},
        {"fieldname": "uc_completed_at", "label": "Admissions follow-up completed at", "fieldtype": "Datetime", "read_only": 1},
        {"fieldname": "uc_due_at_completion", "label": "Admissions due time at completion", "fieldtype": "Datetime", "read_only": 1, "hidden": 1},
    ], "User": [
        {"fieldname": "uc_admissions_designation", "label": "Admissions designation", "fieldtype": "Data", "permlevel": 1, "insert_after": "last_name"},
        {"fieldname": "uc_admissions_unavailable", "label": "Unavailable for admissions distribution", "fieldtype": "Check", "permlevel": 1, "insert_after": "uc_admissions_designation"},
        {"fieldname": "uc_admissions_programmes", "label": "Admissions programme specializations", "fieldtype": "Small Text", "permlevel": 1, "insert_after": "uc_admissions_unavailable"},
    ], "CRM Call Log": [
        {"fieldname": "uc_connected_at", "label": "Connected at", "fieldtype": "Datetime", "read_only": 1},
        {"fieldname": "uc_route", "label": "Admissions route", "fieldtype": "Data", "read_only": 1},
        {"fieldname": "uc_outcome", "label": "Counselling outcome", "fieldtype": "Data", "read_only": 1},
        {"fieldname": "uc_call_comment", "label": "Counselling note", "fieldtype": "Link", "options": "Comment", "read_only": 1},
        {"fieldname": "uc_call_follow_up", "label": "Callback due", "fieldtype": "Datetime", "read_only": 1},
        {"fieldname": "uc_wrap_hash", "label": "Call summary key", "fieldtype": "Data", "hidden": 1, "read_only": 1},
        {"fieldname": "uc_queue_until", "label": "Simulated wait deadline", "fieldtype": "Datetime", "hidden": 1, "read_only": 1},
        {"fieldname": "uc_offer_until", "label": "Simulated offer deadline", "fieldtype": "Datetime", "hidden": 1, "read_only": 1},
        {"fieldname": "uc_intake_note", "label": "Unlinked call note", "fieldtype": "Small Text", "read_only": 1},
        {"fieldname": "uc_call_draft", "label": "Agent draft", "fieldtype": "Long Text", "hidden": 1, "permlevel": 1, "read_only": 1},
        {"fieldname": "uc_call_draft_revision", "label": "Agent draft revision", "fieldtype": "Int", "hidden": 1, "permlevel": 1, "read_only": 1},
    ]}, update=True)
    for dt, columns in [("UC Outbox", ["state", "creation"]), ("UC Endpoint", ["lead", "channel"]), ("UC Consent Event", ["endpoint", "creation"]), ("UC Provider Event", ["lead", "creation"]), ("UC Campaign Recipient", ["campaign", "lead"])]:
        frappe.db.add_index(dt, columns)
    for dt, columns in [
        ("CRM Lead", ["lead_owner", "uc_stage"]),
        ("Notification Log", ["for_user", "app", "creation"]),
        ("UC Outbox", ["requested_by", "creation"]),
        ("UC Provider Event", ["outbox", "occurred_at"]),
        ("CRM Call Log", ["receiver", "start_time"]),
        ("CRM Call Log", ["medium", "type", "status", "start_time"]),
        ("ToDo", ["uc_completed_by", "uc_completed_at"]),
        ("UC Access Audit", ["actor", "occurred_at"]),
        ("UC Access Audit", ["subject_user", "occurred_at"]),
        ("UC Reference Resource", ["state", "programme"]),
        ("UC Personal Reference Note", ["owner", "archived"]),
    ]:
        frappe.db.add_index(dt, columns)
    seed_configuration()


def seed_configuration():
    for channel in ("WhatsApp", "SMS", "Voice"):
        key = "dummy-" + channel.lower()
        if not frappe.db.exists("UC Provider Account", {"account_key": key}):
            frappe.get_doc({"doctype": "UC Provider Account", "account_key": key, "title": channel + " simulator", "channel": channel, "provider": "Dummy", "enabled": 1, "sender_identity": "SIMULATED"}).insert(ignore_permissions=True)
    templates = [
        ("campus-visit-en-v1", "Campus visit invitation", "WhatsApp", "Hello {first_name}, we would love to show you our campus. Reply with a convenient day to explore {programme}."),
        ("application-checklist-en-v1", "Application checklist", "WhatsApp", "Hi {first_name}, your next step for {programme} is to complete your application and upload your academic documents. We are here to help."),
        ("programme-resource-reply-en-v1", "Invite a reply for programme information", "WhatsApp", "Hi {first_name}, please reply here when you’re ready and we can share the programme information you requested."),
        ("enquiry-acknowledgement-en-v1", "Enquiry acknowledgement", "WhatsApp", "Hello {first_name}, we received your enquiry about {programme}. An admissions counsellor will contact you soon."),
        ("programme-summary-en-v1", "Programme information", "WhatsApp", "Hi {first_name}, we can walk you through the curriculum and entry requirements for {programme}. Reply to request the details."),
        ("brochure-request-en-v1", "Brochure sharing", "WhatsApp", "Hi {first_name}, the {programme} brochure is ready. Reply here so we can share the admissions guide."),
        ("counselling-appointment-en-v1", "Counselling appointment", "WhatsApp", "Hello {first_name}, please confirm a convenient time to discuss {programme} with your admissions counsellor."),
        ("missing-documents-en-v1", "Missing documents", "WhatsApp", "Hi {first_name}, we still need documents to review your {programme} application. Reply here for the checklist."),
        ("scholarship-guidance-en-v1", "Scholarship information", "WhatsApp", "Hi {first_name}, admissions can help you check scholarship options for {programme}. Reply for the eligibility details."),
        ("application-deadline-en-v1", "Admission deadline", "WhatsApp", "Hi {first_name}, the application deadline for {programme} is approaching. Please check your admissions portal or contact your counsellor."),
        ("application-status-en-v1", "Application status update", "WhatsApp", "Hello {first_name}, there is an update on your {programme} application. Please open your admissions portal to review it."),
        ("follow-up-sms-en-v1", "Counselling follow-up", "SMS", "Hi {first_name}, your admissions counsellor is ready to help with {programme}. Contact admissions to arrange a convenient time."),
        ("application-sms-en-v1", "Application reminder", "SMS", "Hello {first_name}, please check the admissions portal to complete your {programme} application."),
    ]
    for key, title, channel, body in templates:
        if not frappe.db.exists("UC Template", {"template_revision_key": key}):
            frappe.get_doc({"doctype": "UC Template", "template_revision_key": key, "title": title, "provider_account": frappe.db.get_value("UC Provider Account", {"account_key": "dummy-" + channel.lower()}), "channel": channel, "body": body, "approval_status": "Approved", "dlt_pe_id": "DUMMY-PE" if channel == "SMS" else "", "dlt_header": "DEMO" if channel == "SMS" else "", "dlt_content_id": "DUMMY-TEMPLATE" if channel == "SMS" else ""}).insert(ignore_permissions=True)
