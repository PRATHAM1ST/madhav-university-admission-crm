"""Counsellor work ordered and authorized against native CRM records."""
from datetime import timedelta
from uuid import uuid4

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime


class TestProductivity(FrappeTestCase):
    def setUp(self):
        from university_communications import api

        frappe.set_user("Administrator")
        self.users = []
        for first in ("Counsellor", "Other"):
            user = frappe.get_doc({
                "doctype": "User", "email": f"test-{uuid4().hex}@example.test",
                "first_name": first, "send_welcome_email": 0,
            }).insert()
            user.add_roles("Admissions Counsellor", "Sales User")
            self.users.append(user.name)
        frappe.set_user(self.users[0])
        self.lead = api.create_lead("Fictional applicant", "B.Tech", "+919999999999")["name"]

    def tearDown(self):
        frappe.set_user("Administrator")

    def test_task_lifecycle_preserves_owner_and_native_due_date(self):
        from university_communications import productivity

        due = (now_datetime() + timedelta(days=2)).replace(microsecond=0)
        task_args = (self.lead, str(due), "Callback", "High", "Confirm details")
        name = productivity.create_task(*task_args, request_key="callback")["name"]
        self.assertEqual(productivity.create_task(*task_args, request_key="callback")["name"], name)
        self.assertEqual(frappe.db.get_value("ToDo", name, "allocated_to"), self.users[0])
        self.assertEqual(frappe.db.get_value("ToDo", name, "date"), due.date())
        self.assertEqual(frappe.db.get_value("CRM Lead", self.lead, "uc_next_follow_up"), due)
        next_due = due + timedelta(hours=2)
        productivity.reschedule_task(name, str(next_due))
        self.assertEqual(frappe.db.get_value("CRM Lead", self.lead, "uc_next_follow_up"), next_due)
        productivity.finish_task(name, "Applicant confirmed")
        self.assertEqual(frappe.db.get_value("ToDo", name, "uc_completion_outcome"), "Applicant confirmed")
        self.assertEqual(frappe.db.get_value("ToDo", name, "uc_completed_by"), self.users[0])
        self.assertIsNone(frappe.db.get_value("CRM Lead", self.lead, "uc_next_follow_up"))
        frappe.set_user(self.users[1])
        with self.assertRaises(frappe.PermissionError):
            productivity.task(name)

    def test_queue_orders_reasons_before_priority_and_ignores_another_owner(self):
        from university_communications import productivity

        now = now_datetime()
        routine = productivity.create_task(self.lead, str(now + timedelta(days=5)), "Follow-up", "High")["name"]
        callback = productivity.create_task(self.lead, str(now + timedelta(days=2)), "Callback", "Low")["name"]
        frappe.db.set_value("ToDo", callback, "uc_due_at", now - timedelta(hours=1))
        queue = productivity.dashboard()["queue"]
        self.assertEqual([row["task"] for row in queue], [callback, routine])
        self.assertEqual(queue[0]["reason"], "Callback is overdue")
        self.assertEqual(queue[0]["panel"], "calling")
        frappe.set_user(self.users[1])
        self.assertEqual(productivity.dashboard()["queue"], [])

    def test_whatsapp_queue_uses_the_existing_read_marker(self):
        from university_communications import api, consent, productivity, whatsapp

        endpoint = consent.current_endpoint(self.lead, "WhatsApp")
        consent.verify_recipient(self.lead, endpoint, "Fictional test contact")
        frappe.set_user("Administrator")
        message = api.simulate_incoming(self.lead, "Can I apply this week?")["name"]
        frappe.set_user(self.users[0])
        self.assertEqual(productivity.dashboard()["queue"][0]["panel"], "whatsapp")
        whatsapp.mark_read(self.lead, message)
        self.assertEqual(productivity.dashboard()["groups"]["whatsapp"]["count"], 0)

    def test_pending_document_status_appears_once_with_a_follow_up(self):
        from university_communications import productivity

        frappe.db.set_value("CRM Lead", self.lead, "uc_document_status", "Pending")
        queue = productivity.dashboard()["queue"]
        self.assertEqual(queue[0]["reason"], "Applicant documents are pending")
        due = now_datetime() + timedelta(days=5)
        task = productivity.create_task(self.lead, str(due), "Missing documents")["name"]
        queue = productivity.dashboard()["queue"]
        self.assertEqual([row.get("task") for row in queue], [task])
