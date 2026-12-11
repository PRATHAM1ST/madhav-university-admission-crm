"""Keep native integration entry points inside the demo's transport boundary."""
import frappe


@frappe.whitelist(allow_guest=True)
def blocked_transport(**kwargs):
    frappe.throw("Use the Admissions Connect communication workspace for simulations.", frappe.PermissionError)


def validate_exotel_settings(doc, method=None):
    if doc.enabled:
        blocked_transport()
