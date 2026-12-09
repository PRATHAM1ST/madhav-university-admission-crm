import frappe
from frappe.sessions import get_csrf_token
from university_communications.permissions import require_staff

no_cache = 1


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=/admissions"
        raise frappe.Redirect
    require_staff()
    context.csrf_token = get_csrf_token()
    context.no_cache = 1
