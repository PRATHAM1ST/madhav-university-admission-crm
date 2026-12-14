"""Expose native Frappe provider records inside the admissions workspace."""
import frappe
from frappe.utils import cint

from university_communications.demo import simulation_enabled
from university_communications.permissions import require_staff


def provider_tools():
    whatsapp = "frappe_whatsapp" in frappe.get_installed_apps()
    return {
        "whatsapp_templates": whatsapp and frappe.has_permission("WhatsApp Templates", "read"),
        "whatsapp_accounts": whatsapp and frappe.has_permission("WhatsApp Account", "read"),
        "exotel_settings": frappe.has_permission("CRM Exotel Settings", "read"),
        "telephony_agents": frappe.has_permission("CRM Telephony Agent", "read"),
    }


@frappe.whitelist(methods=["GET"])
def whatsapp_templates(search="", offset=0):
    require_staff()
    if not provider_tools()["whatsapp_templates"]:
        frappe.throw("Frappe WhatsApp templates are unavailable for this user.", frappe.PermissionError)
    filters = {"status": "APPROVED", "for_doctype": ["in", ["CRM Lead", ""]]}
    if search := str(search or "").strip()[:120]:
        filters["template_name"] = ["like", f"%{search}%"]
    rows = frappe.get_list(
        "WhatsApp Templates", filters=filters,
        fields=["name", "template_name", "template", "language", "category", "footer"],
        order_by="template_name asc, name asc", limit_start=max(0, cint(offset)), limit_page_length=21,
    )
    return {"items": rows[:20], "has_more": len(rows) > 20}


@frappe.whitelist(allow_guest=True)
def blocked_transport(**kwargs):
    frappe.throw("Use the Admissions Connect communication workspace for simulations.", frappe.PermissionError)


def validate_exotel_settings(doc, method=None):
    if doc.enabled:
        blocked_transport()


def validate_whatsapp_account(doc, method=None):
    if simulation_enabled() and doc.status == "Active":
        frappe.throw("Keep native WhatsApp accounts inactive on the admissions demo site.", frappe.PermissionError)
