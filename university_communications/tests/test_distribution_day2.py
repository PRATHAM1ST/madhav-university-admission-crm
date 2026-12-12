from datetime import timedelta
from uuid import uuid4

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime

from university_communications import api, assignments, productivity


class TestDistributionDay2(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.programme = "Fictional " + uuid4().hex
        self.users = []
        for number in range(2):
            user = frappe.get_doc({"doctype": "User", "email": f"dist-{uuid4().hex}@example.test",
                                   "first_name": f"Distribution {number}", "send_welcome_email": 0}).insert()
            user.add_roles("Admissions Counsellor", "Sales User")
            frappe.db.set_value("User", user.name, "uc_admissions_programmes", self.programme)
            self.users.append(user.name)

    def tearDown(self):
        frappe.set_user("Administrator")

    def lead(self, programme=None):
        return api.create_lead("Fictional enquiry", programme or self.programme, "+919999999999")["name"]

    def test_counsellor_can_create_and_assign_their_own_new_lead(self):
        owner = self.users[0]
        frappe.set_user(owner)
        lead = self.lead()
        self.assertEqual(frappe.db.get_value("CRM Lead", lead, "lead_owner"), owner)
        self.assertTrue(frappe.db.exists("ToDo", {
            "reference_type": "CRM Lead", "reference_name": lead, "allocated_to": owner, "status": "Open",
        }))

    def test_programme_preview_reports_closed_missing_and_without_specialist(self):
        first, second = self.users
        frappe.db.set_value("User", first, "uc_admissions_unavailable", 1)
        active, unknown, terminal = self.lead(), self.lead("Other programme"), self.lead()
        api.update_lead(terminal, stage="Admitted")
        selected = [active, unknown, terminal, "nonexistent-enquiry"]
        plan = assignments.preview(selected, strategy="programme")
        self.assertEqual([row["assigned_to"] for row in plan["items"]], [second])
        self.assertEqual({row["name"] for row in plan["excluded"]}, {unknown, terminal, "nonexistent-enquiry"})
        eligible = next(row for row in plan["counsellors"] if row["name"] == second)
        self.assertEqual(eligible["projected_workload"], eligible["workload"] + 1)

    def test_confirmation_rejects_changed_workload_and_selected_record(self):
        target = self.users[0]
        chosen, unrelated = self.lead(), self.lead()
        args = {"strategy": "selective", "counsellor": target}
        preview = assignments.preview([chosen], **args)
        api.update_lead(unrelated, assigned_to=target)
        self.assertEqual(frappe.db.get_value("CRM Lead", unrelated, "lead_owner"), target)
        with self.assertRaisesRegex(frappe.ValidationError, "fresh preview"):
            assignments.distribute([chosen], preview["preview_hash"], **args)
        preview = assignments.preview([chosen], **args)
        api.update_lead(chosen, priority="High")
        with self.assertRaisesRegex(frappe.ValidationError, "fresh preview"):
            assignments.distribute([chosen], preview["preview_hash"], **args)

    def test_round_robin_continues_across_confirmations(self):
        first, second = self.lead(), self.lead()
        options = {"strategy": "round_robin"}
        selected = assignments.preview([first], **options)
        self.assertEqual(assignments.distribute([first], selected["preview_hash"], **options)["assigned"], 1)
        latest = assignments.preview([second], **options)
        self.assertNotEqual(selected["items"][0]["assigned_to"], latest["items"][0]["assigned_to"])

    def test_native_owner_change_transfers_open_work_and_preserves_completed_attribution(self):
        owner, new_owner = self.users
        lead = self.lead()
        api.update_lead(lead, assigned_to=owner)
        self.assertEqual(frappe.db.get_value("CRM Lead", lead, "lead_owner"), owner)
        frappe.set_user(owner)
        due = str(now_datetime() + timedelta(days=2))
        completed = productivity.create_task(lead, due)["name"]
        productivity.finish_task(completed, "Confirmed")
        pending = productivity.create_task(lead, due)["name"]
        frappe.set_user("Administrator")
        doc = frappe.get_doc("CRM Lead", lead)
        doc.lead_owner = new_owner
        doc.save()
        self.assertEqual(frappe.db.get_value("ToDo", pending, "allocated_to"), new_owner)
        self.assertEqual(frappe.db.get_value("ToDo", completed, "uc_completed_by"), owner)
        self.assertTrue(frappe.db.exists("UC Access Audit", {
            "lead": lead, "action": "Lead assigned", "before_value": owner, "after_value": new_owner,
        }))
        frappe.set_user(owner)
        with self.assertRaises(frappe.PermissionError):
            api.lead_detail(lead)

    def test_native_todo_cannot_reassign_or_remove_the_lead_owner(self):
        owner, other = self.users
        lead = self.lead()
        api.update_lead(lead, assigned_to=owner)
        task_name = frappe.db.get_value("ToDo", {
            "reference_type": "CRM Lead", "reference_name": lead, "allocated_to": owner, "status": "Open",
        }, "name")
        frappe.set_user(owner)
        rogue = frappe.get_doc({"doctype": "ToDo", "reference_type": "CRM Lead", "reference_name": lead,
                                "allocated_to": other, "description": "Transfer this enquiry"})
        with self.assertRaises(frappe.PermissionError):
            rogue.insert()
        task = frappe.get_doc("ToDo", task_name)
        task.status = "Cancelled"
        with self.assertRaises(frappe.PermissionError):
            task.save()
        self.assertEqual(frappe.db.get_value("CRM Lead", lead, "lead_owner"), owner)
