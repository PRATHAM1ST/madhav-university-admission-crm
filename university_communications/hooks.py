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
scheduler_events = {"cron": {"* * * * *": ["university_communications.dispatch.sweep"]}}
doc_events = {"CRM Lead": {"validate": "university_communications.permissions.validate_lead"}}

permission_query_conditions = {
    "CRM Lead": "university_communications.permissions.lead_query",
    "CRM Call Log": "university_communications.permissions.call_query",
    **{name: "university_communications.permissions.related_query_" + name.lower().replace(" ", "_") for name in (
        "UC Endpoint", "UC Consent Event", "UC Suppression", "UC Outbox", "UC Dispatch Attempt", "UC Provider Event", "UC Recording Asset", "UC Access Audit"
    )},
}
has_permission = {
    "CRM Lead": "university_communications.permissions.lead_permission",
    "CRM Call Log": "university_communications.permissions.call_permission",
    **{name: "university_communications.permissions.related_permission" for name in (
        "UC Endpoint", "UC Consent Event", "UC Suppression", "UC Outbox", "UC Dispatch Attempt", "UC Provider Event", "UC Recording Asset", "UC Access Audit"
    )},
}
