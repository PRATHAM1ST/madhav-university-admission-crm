"""Keep native private CRM Lead file access aligned with the lead's current permissions."""

import frappe
from frappe.core.doctype.file.file import File

from university_communications.permissions import can_access_lead


def lead_file_permission(doc, ptype=None, user=None, **kwargs):
    if not doc.is_private or doc.attached_to_doctype != "CRM Lead" or not doc.attached_to_name:
        return None
    if not can_access_lead(doc.attached_to_name, user):
        return False
    try:
        lead = frappe.get_doc("CRM Lead", doc.attached_to_name)
    except frappe.DoesNotExistError:
        return False
    needed = "write" if ptype in ("write", "delete", "share") else "read"
    if not lead.has_permission(needed, user=user):
        return False
    return None


class AdmissionsFile(File):
    def is_downloadable(self):
        return lead_file_permission(self, ptype="read") is not False and super().is_downloadable()
