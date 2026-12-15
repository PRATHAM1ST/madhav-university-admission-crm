"""Apply the same assigned-lead boundary to commands, lists and direct REST reads."""
import frappe
from university_communications.domain import LOST_REASONS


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


def can_access_lead(name, user=None, *, for_update=False):
    user = user or frappe.session.user
    if user == "Guest":
        return False
    if is_manager(user):
        return True
    return ("Admissions Counsellor" in frappe.get_roles(user)
            and frappe.db.get_value("CRM Lead", name, "lead_owner", for_update=for_update) == user)


def require_lead(name, *, write=False, for_update=False):
    require_staff()
    if not can_access_lead(name):
        frappe.throw("This enquiry is not assigned to you.", frappe.PermissionError)
    doc = frappe.get_doc("CRM Lead", name, for_update=for_update)
    if for_update and not is_manager() and doc.lead_owner != frappe.session.user:
        frappe.throw("This enquiry is not assigned to you.", frappe.PermissionError)
    doc.check_permission("write" if write else "read")
    return doc


def visible_lead_select(fields):
    """Compose a permission-filtered Frappe query into a parameterized SQL statement."""
    query = frappe.get_list("CRM Lead", fields=fields, limit_page_length=0, order_by="", run=False)
    if not isinstance(query, str):
        frappe.throw("Enquiry read permission is required.", frappe.PermissionError)
    return query.replace("%", "%%")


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


def todo_query(user=None):
    user = user or frappe.session.user
    if is_manager(user):
        return ""
    quoted = frappe.db.escape(user)
    return f"""(coalesce(`tabToDo`.uc_follow_up,0)=0 or `tabToDo`.reference_type!='CRM Lead'
        or (`tabToDo`.allocated_to={quoted} and `tabToDo`.reference_name in
            (select name from `tabCRM Lead` where lead_owner={quoted})))"""


def todo_permission(doc, user=None, permission_type=None, **kwargs):
    user = user or frappe.session.user
    if (doc.uc_follow_up and doc.reference_type == "CRM Lead" and not is_manager(user)
            and (doc.allocated_to != user or not can_access_lead(doc.reference_name, user))):
        return False
    return None


def personal_note_query(user=None):
    user = user or frappe.session.user
    return "`tabUC Personal Reference Note`.owner = " + frappe.db.escape(user)


def personal_note_permission(doc, user=None, permission_type=None, **kwargs):
    if doc.owner != (user or frappe.session.user):
        return False
    return None


def validate_lead(doc, method=None):
    previous = doc.get_doc_before_save()
    if doc.uc_stage == "Not interested" and (not previous or previous.uc_stage != doc.uc_stage):
        if doc.uc_lost_reason not in LOST_REASONS:
            frappe.throw("Choose a reason for closing the enquiry.")
    if doc.uc_stage != "Not interested" and previous and previous.uc_stage != doc.uc_stage:
        doc.uc_lost_reason = None
    if doc.is_new():
        if not is_manager() and doc.lead_owner != frappe.session.user:
            frappe.throw("Only managers can assign an enquiry to another user.", frappe.PermissionError)
        return
    if previous and doc.lead_owner != previous.lead_owner and not is_manager():
        frappe.throw("Only managers can reassign an enquiry.", frappe.PermissionError)
    if previous and doc.mobile_no != previous.mobile_no and frappe.db.exists("UC Endpoint", {"lead": doc.name}):
        frappe.throw("This lead has verified communication endpoints. Phone changes require recipient review; create a separate enquiry until that workflow is implemented.")
    if previous and doc.uc_programme != previous.uc_programme and doc.uc_reference_programme:
        if doc.uc_programme != frappe.db.get_value("UC Programme", doc.uc_reference_programme, "title"):
            doc.uc_reference_programme = None


# Frappe resolves hook functions by dotted path; bind the DocType in each closure.
for _doctype in ("UC Endpoint", "UC Consent Event", "UC Suppression", "UC Outbox", "UC Dispatch Attempt", "UC Provider Event", "UC Recording Asset", "UC Access Audit"):
    globals()["related_query_" + _doctype.lower().replace(" ", "_")] = lambda user=None, doctype=_doctype: related_query(doctype, user)
