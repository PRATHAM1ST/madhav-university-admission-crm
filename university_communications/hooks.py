app_name = "university_communications"
app_title = "Admissions Connect"
app_publisher = "Admissions Connect"
app_description = "Admissions CRM with simulated communications"
app_email = "support@example.invalid"
app_license = "MIT"
required_apps = ["frappe", "crm"]
before_install = "university_communications.install.create_roles"
after_install = "university_communications.install.after_install"
after_migrate = "university_communications.install.after_migrate"
website_route_rules = [{"from_route": "/admissions/<path:app_path>", "to_route": "admissions"}]
override_doctype_class = {
    "CRM Lead": "university_communications.assignments.AdmissionsCRMLead",
    "WhatsApp Account": "university_communications.whatsapp_account.AdmissionsWhatsAppAccount",
    "File": "university_communications.private_files.AdmissionsFile",
}
scheduler_events = {"cron": {"* * * * *": [
    "university_communications.dispatch.sweep",
    "university_communications.calls.sweep_waiting",
    "university_communications.campaigns.sweep_scheduled",
    "university_communications.notifications.sweep_reminders",
]}}
override_whitelisted_methods = {
    path: "university_communications.native.blocked_transport" for path in (
        "crm.integrations.exotel.handler.make_a_call",
        "crm.integrations.exotel.handler.handle_request",
        "crm.api.whatsapp.create_whatsapp_message",
        "crm.api.whatsapp.send_whatsapp_template",
        "crm.api.whatsapp.react_on_whatsapp_message",
        "frappe_whatsapp.utils.webhook.webhook",
    )
}
override_whitelisted_methods["crm.api.notifications.get_notifications"] = "university_communications.activity.native_notifications"
doc_events = {
    "Assignment Rule": {"validate": "university_communications.assignments.validate_assignment_rule"},
    "Comment": {"after_insert": "university_communications.notifications.note_changed"},
    "CRM Exotel Settings": {"before_validate": "university_communications.native.validate_exotel_settings"},
    "WhatsApp Account": {"before_validate": "university_communications.native.validate_whatsapp_account"},
    "UC Template": {"validate": "university_communications.whatsapp.reset_changed_template"},
    "CRM Lead": {
        "validate": "university_communications.permissions.validate_lead",
        "on_update": "university_communications.performance.track_lead",
    },
    "ToDo": {
        "validate": "university_communications.assignments.validate_lead_todo",
        "before_save": "university_communications.performance.track_follow_up",
        "on_update": "university_communications.notifications.task_changed",
    },
}

permission_query_conditions = {
    "ToDo": "university_communications.permissions.todo_query",
    "CRM Lead": "university_communications.permissions.lead_query",
    "CRM Call Log": "university_communications.permissions.call_query",
    "UC Personal Reference Note": "university_communications.permissions.personal_note_query",
    **{name: "university_communications.permissions.related_query_" + name.lower().replace(" ", "_") for name in (
        "UC Endpoint", "UC Consent Event", "UC Suppression", "UC Outbox", "UC Dispatch Attempt", "UC Provider Event", "UC Recording Asset", "UC Access Audit"
    )},
}
has_permission = {
    "File": "university_communications.private_files.lead_file_permission",
    "ToDo": "university_communications.permissions.todo_permission",
    "CRM Lead": "university_communications.permissions.lead_permission",
    "CRM Call Log": "university_communications.permissions.call_permission",
    "UC Personal Reference Note": "university_communications.permissions.personal_note_permission",
    **{name: "university_communications.permissions.related_permission" for name in (
        "UC Endpoint", "UC Consent Event", "UC Suppression", "UC Outbox", "UC Dispatch Attempt", "UC Provider Event", "UC Recording Asset", "UC Access Audit"
    )},
}
