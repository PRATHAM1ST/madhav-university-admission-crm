import frappe
from frappe.model.document import Document


class ImmutableRecord(Document):
    def validate(self):
        if not self.is_new():
            frappe.throw("Evidence records cannot be edited. Append a new event instead.")

    def on_trash(self):
        frappe.throw("Evidence records cannot be deleted through the document API.")
