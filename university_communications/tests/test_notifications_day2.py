from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime

from university_communications import api


class TestNotificationsDay2(FrappeTestCase):
    def test_delivery_dedup_mark_read_and_reassignment(self):
        from university_communications import notifications
        from university_communications.permissions import require_lead

        self.addCleanup(frappe.set_user, "Administrator")
        users = ("uc.notices.one@example.test", "uc.notices.two@example.test")
        for index, user in enumerate(users):
            if not frappe.db.exists("User", user):
                row = frappe.get_doc({
                    "doctype": "User", "email": user, "first_name": f"Fictional {index}",
                    "send_welcome_email": 0,
                }).insert(ignore_permissions=True)
                row.add_roles("Admissions Counsellor", "Sales User")
        frappe.set_user(users[0])
        lead = api.create_lead("Fictional notification", "Example programme", "+910000001981")["name"]
        with patch("university_communications.notifications.frappe.publish_realtime") as publish:
            notifications.notify("Incoming WhatsApp message", "CRM Lead", lead, users, source="fixture")
            notifications.notify("Incoming WhatsApp message", "CRM Lead", lead, users, source="fixture")
            for args, kwargs in publish.call_args_list:
                self.assertEqual(args, ("uc_workspace_update", {"scope": "notifications"}))
                self.assertEqual(kwargs["room"], f"user:{users[0]}")
                self.assertTrue(kwargs["after_commit"])
        items = [item for item in notifications.inbox()["items"] if item.document_name == lead]
        self.assertEqual(len(items), 1)
        notice = items[0]
        notifications.mark_read(notice.name)
        self.assertEqual(frappe.db.get_value("Notification Log", notice.name, "read"), 1)
        frappe.set_user(users[1])
        with self.assertRaises(frappe.PermissionError):
            notifications.mark_read(notice.name)
        frappe.set_user("Administrator")
        api.update_lead(lead, assigned_to=users[1])
        frappe.set_user(users[0])
        self.assertFalse(any(item.document_name == lead for item in notifications.inbox()["items"]))
        with self.assertRaises(frappe.PermissionError):
            require_lead(lead)

    def test_due_reminder_is_persisted_once_and_mark_all(self):
        from university_communications import notifications, productivity

        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, "Administrator")
        lead = api.create_lead("Fictional reminder", "Example programme", "+910000001982")["name"]
        task = productivity.create_task(lead, now_datetime() + timedelta(minutes=12), notes="Fictional note")["name"]
        notifications.sweep_reminders()
        notifications.sweep_reminders()
        rows = [row for row in notifications.inbox()["items"] if row.document_name == task]
        self.assertEqual([row.title for row in rows], ["Follow-up reminder"])
        notifications.mark_read()
        self.assertEqual(notifications.inbox()["unread"], 0)
