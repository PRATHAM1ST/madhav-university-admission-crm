"""Apply the same assigned-lead boundary to commands, lists and direct REST reads."""
import frappe


def is_manager(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or bool(set(frappe.get_roles(user)) & {"System Manager", "Admissions Manager"})


def require_staff():
    if frappe.session.user == "Guest" or not (is_manager() or "Admissions Counsellor" in frappe.get_roles()):
        frappe.throw("Admissions access is required.", frappe.PermissionError)


def require_manager():
    require_staff()
    if not is_manager():
        frappe.throw("An admissions manager must perform this action.", frappe.PermissionError)


def can_access_lead(name, user=None):
    user = user or frappe.session.user
    if user == "Guest":
        return False
    if is_manager(user):
        return True
    return "Admissions Counsellor" in frappe.get_roles(user) and frappe.db.get_value("CRM Lead", name, "lead_owner") == user


def require_lead(name, *, write=False):
    require_staff()
    if not can_access_lead(name):
        frappe.throw("This enquiry is not assigned to you.", frappe.PermissionError)
    doc = frappe.get_doc("CRM Lead", name)
    doc.check_permission("write" if write else "read")
    return doc


def lead_query(user=None):
    user = user or frappe.session.user
    if is_manager(user):
        return ""
    return "`tabCRM Lead`.lead_owner = " + frappe.db.escape(user) if "Admissions Counsellor" in frappe.get_roles(user) else "1=0"


def lead_permission(doc, user=None, permission_type=None, **kwargs):
    if not can_access_lead(doc.name, user) and not (doc.is_new() and doc.lead_owner == (user or frappe.session.user)):
        return False
    return None


def related_permission(doc, user=None, permission_type=None, **kwargs):
    if not is_manager(user) and (not doc.get("lead") or not can_access_lead(doc.lead, user)):
        return False
    return None


def related_query(doctype, user=None):
    user = user or frappe.session.user
    if is_manager(user):
        return ""
    if "Admissions Counsellor" not in frappe.get_roles(user):
        return "1=0"
    return f"`tab{doctype}`.lead in (select name from `tabCRM Lead` where lead_owner = {frappe.db.escape(user)})"


def call_query(user=None):
    user = user or frappe.session.user
    if is_manager(user):
        return ""
    return "`tabCRM Call Log`.reference_doctype = 'CRM Lead' and `tabCRM Call Log`.reference_docname in (select name from `tabCRM Lead` where lead_owner = " + frappe.db.escape(user) + ")"


def call_permission(doc, user=None, permission_type=None, **kwargs):
    if not is_manager(user) and (doc.reference_doctype != "CRM Lead" or not can_access_lead(doc.reference_docname, user)):
        return False
    return None


# Frappe resolves hook functions by dotted path; bind the DocType in each closure.
for _doctype in ("UC Endpoint", "UC Consent Event", "UC Suppression", "UC Outbox", "UC Dispatch Attempt", "UC Provider Event", "UC Recording Asset", "UC Access Audit"):
    globals()["related_query_" + _doctype.lower().replace(" ", "_")] = lambda user=None, doctype=_doctype: related_query(doctype, user)
