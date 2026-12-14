import uuid

import frappe
from frappe.tests.utils import FrappeTestCase

from university_communications import api


class TestLeadWorkspace(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, "Administrator")
        self.marker = uuid.uuid4().hex[:8]
        for number in (1, 2):
            email = self.user(number)
            if not frappe.db.exists("User", email):
                user = frappe.get_doc({
                    "doctype": "User", "email": email, "first_name": f"Demo {number}",
                    "send_welcome_email": 0,
                }).insert(ignore_permissions=True)
                user.add_roles("Admissions Counsellor", "Sales User")
        self.leads = []
        phone = f"+9100{int(self.marker, 16) % 100000000:08d}"
        for number in (1, 2):
            frappe.set_user(self.user(number))
            self.leads.append(api.create_lead(self.marker, "Fictional Course", phone)["name"])

    def user(self, number):
        return f"lead-workspace-{number}@example.test"

    def test_scope_counts_and_duplicate_candidates(self):
        from university_communications import lead_workspace

        frappe.set_user(self.user(1))
        result = lead_workspace.list_view(search=self.marker)
        self.assertEqual([row.name for row in result["items"]], self.leads[:1])
        self.assertEqual(result["counts"]["new"], 1)
        self.assertEqual(lead_workspace.duplicates(self.leads[0]), [])
        with self.assertRaises(frappe.PermissionError):
            lead_workspace.export_csv(search=self.marker)
        frappe.set_user("Administrator")
        self.assertEqual(lead_workspace.duplicates(self.leads[0])[0]["name"], self.leads[1])

    def test_stage_validates_reason_and_rejects_stale_card(self):
        from university_communications import lead_workspace

        frappe.set_user(self.user(1))
        lead = self.leads[0]
        with self.assertRaises(frappe.ValidationError):
            lead_workspace.move(lead, "Not interested", previous="New")
        lead_workspace.move(lead, "Contacted", previous="New")
        with self.assertRaises(frappe.ValidationError):
            lead_workspace.move(lead, "Admitted", previous="New")
        lead_workspace.move(lead, "Not interested", previous="Contacted", lost_reason="Chose another institution")
        self.assertEqual(frappe.db.get_value("CRM Lead", lead, "uc_lost_reason"), "Chose another institution")
        self.assertTrue(frappe.db.exists("UC Access Audit", {
            "lead": lead, "action": "Stage changed", "after_value": "Not interested", "actor": self.user(1),
        }))

    def test_saved_views_are_private(self):
        from university_communications import lead_workspace

        frappe.set_user(self.user(1))
        lead_workspace.save_view("My high priority", {"view": "hot"}, ["programme"], "board")
        self.assertEqual(lead_workspace.saved_views()[0]["filters"], {"view": "hot"})
        frappe.set_user(self.user(2))
        self.assertEqual(lead_workspace.saved_views(), [])

    def test_csv_preview_import_retry_and_export(self):
        from university_communications import lead_workspace

        frappe.set_user(self.user(1))
        csv_text = f"first_name,programme,phone\n{self.marker}-csv,Example programme,+910000009816\n"
        with self.assertRaises(frappe.PermissionError):
            lead_workspace.import_csv(csv_text)
        frappe.set_user("Administrator")
        preview = lead_workspace.import_csv(csv_text)
        self.assertEqual(preview["imported"], 0)
        self.assertFalse(frappe.db.exists("CRM Lead", {"first_name": f"{self.marker}-csv"}))
        self.assertEqual(lead_workspace.import_csv(csv_text, confirmed=1)["imported"], 1)
        self.assertEqual(lead_workspace.import_csv(csv_text, confirmed=1)["imported"], 0)
        result = lead_workspace.export_csv(search=f"{self.marker}-csv")
        self.assertIn(f"{self.marker}-csv", result)
