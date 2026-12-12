"""Campaign approval and execution tests using fictional recipients."""
from datetime import timedelta
from unittest.mock import patch
import uuid

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime

from university_communications import api, campaigns, consent
from university_communications.dispatch import dispatch_intent


class TestCampaignsDay2(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.reviewer = "campaign-reviewer@example.test"
        self.counsellor = "campaign-counsellor@example.test"
        for user, roles in ((self.reviewer, ("Admissions Manager", "Sales Manager")),
                            (self.counsellor, ("Admissions Counsellor", "Sales User"))):
            if not frappe.db.exists("User", user):
                frappe.get_doc({"doctype": "User", "email": user, "first_name": "Fictional campaign staff",
                                "enabled": 1, "send_welcome_email": 0}).insert(ignore_permissions=True).add_roles(*roles)
        fixture_id = str(uuid.uuid4())
        self.key = "Campaign test " + fixture_id
        self.programme = "Fictional Botany " + fixture_id
        self.lead = api.create_lead("Alba", self.programme, "+919999992729", source_key=self.key,
                                    cycle="2099", city="Fictional campus", source="Example fair")["name"]
        self.endpoint = consent.current_endpoint(self.lead, "SMS")
        consent.verify_recipient(self.lead, self.endpoint, "Fictional testing only")
        api.record_consent(self.lead, "SMS", "Grant", "Fictional evidence")
        self.template = frappe.db.get_value("UC Template", {"template_revision_key": "application-sms-en-v1"})
        self.enqueue = patch("frappe.enqueue")
        self.enqueue.start()
        self.addCleanup(self.enqueue.stop)
        self.addCleanup(frappe.set_user, "Administrator")

    def save(self, **values):
        return campaigns.save_campaign(self.key, self.template, [self.lead], **values)["name"]

    def test_filter_preview_recheck_and_report(self):
        name = campaigns.save_campaign(self.key, self.template, filters={"programme": self.programme, "intake": "2099",
                                       "location": "Fictional campus", "enquiry_source": "Example fair", "stage": "New",
                                       "counsellor": "Administrator", "consent_eligibility": "eligible"}, channel="SMS",
                                       purpose="Test intake reminder")["name"]
        preview = campaigns.preview_campaign(name)
        self.assertEqual(preview["eligible_count"], 1)
        self.assertIn("Alba", preview["items"][0]["rendered_message"])
        self.assertEqual(preview["cost"]["units"], 1)
        with self.assertRaises(frappe.ValidationError):
            campaigns.approve_campaign(name, preview["snapshot_hash"])
        frappe.set_user(self.counsellor)
        with self.assertRaises(frappe.PermissionError):
            campaigns.get_campaign(name)
        frappe.set_user(self.reviewer)
        campaigns.approve_campaign(name, preview["snapshot_hash"])
        api.record_consent(self.lead, "SMS", "Revoke", "Fictional withdrawal")
        campaigns.dispatch_campaign(name)
        report = campaigns.get_campaign(name)
        self.assertEqual(report["campaign"]["channel"], "SMS")
        self.assertNotIn("Read", report["delivery"]["counts"])
        self.assertEqual(report["delivery"]["counts"]["Excluded"], 1)
        self.assertIn("opted out", report["items"][0]["execution_reason"])
        self.assertFalse(frappe.db.exists("UC Outbox", {"campaign": name}))

    def test_approval_binds_configuration_and_recipient_snapshot(self):
        name = self.save(channel="SMS", purpose="Application reminder")
        preview = campaigns.preview_campaign(name)
        frappe.set_user(self.reviewer)
        campaigns.approve_campaign(name, preview["snapshot_hash"])
        frappe.db.set_value("UC Campaign", name, "purpose", "Changed directly")
        with self.assertRaises(frappe.ValidationError):
            campaigns.dispatch_campaign(name)
        self.assertFalse(frappe.db.exists("UC Outbox", {"campaign": name}))
        preview = campaigns.preview_campaign(name)
        recipient = frappe.db.get_value("UC Campaign Recipient", {"campaign": name}, "name")
        frappe.db.set_value("UC Campaign Recipient", recipient, "rendered_message", "Replaced")
        with self.assertRaises(frappe.ValidationError):
            campaigns.approve_campaign(name, preview["snapshot_hash"])

    def test_scheduled_queue_is_due_and_idempotent(self):
        due = now_datetime() + timedelta(minutes=15)
        name = self.save(channel="SMS", scheduled_at=due)
        preview = campaigns.preview_campaign(name)
        frappe.set_user(self.reviewer)
        campaigns.approve_campaign(name, preview["snapshot_hash"])
        with self.assertRaises(frappe.ValidationError):
            campaigns.dispatch_campaign(name)
        self.assertFalse(frappe.db.exists("UC Outbox", {"campaign": name}))
        with patch("university_communications.campaigns.now_datetime", return_value=due + timedelta(minutes=1)):
            campaigns.run_scheduled(name)
            campaigns.run_scheduled(name)
        self.assertEqual(frappe.db.count("UC Outbox", {"campaign": name}), 1)
        campaigns.stop_campaign(name)
        self.assertEqual(campaigns.get_campaign(name)["delivery"]["counts"]["Cancelled"], 1)

    def test_contact_date_targeting_and_rejection(self):
        outbox = api.send_message(self.lead, "SMS", self.key, template=self.template)["name"]
        frappe.db.set_value("UC Outbox", outbox, "state", "Delivered")
        today = now_datetime().date().isoformat()
        self.assertIn(self.programme, campaigns.audience_options()["programme"])
        name = campaigns.save_campaign(self.key, self.template, filters={"programme": self.programme,
                                       "last_contact_from": today, "last_contact_through": today})["name"]
        preview = campaigns.preview_campaign(name)
        self.assertEqual([item["lead"] for item in preview["items"]], [self.lead])
        with self.assertRaises(frappe.ValidationError):
            campaigns.reject_campaign(name, preview["snapshot_hash"], "Fictional test")
        frappe.set_user(self.reviewer)
        campaigns.reject_campaign(name, preview["snapshot_hash"], "Confirm the audience")
        detail = campaigns.get_campaign(name)
        self.assertEqual(detail["campaign"]["review_reason"], "Confirm the audience")
        self.assertEqual(detail["history"][0].action, "Campaign rejected")
        with self.assertRaises(frappe.ValidationError):
            campaigns.dispatch_campaign(name)

    def test_sender_checks_approved_payload(self):
        name = self.save()
        preview = campaigns.preview_campaign(name)
        frappe.set_user(self.reviewer)
        campaigns.approve_campaign(name, preview["snapshot_hash"])
        campaigns.dispatch_campaign(name)
        intent = frappe.get_doc("UC Outbox", {"campaign": name})
        template = frappe.get_doc("UC Template", intent.template)
        self.assertIsNone(campaigns.delivery_error(intent, template))
        intent.variables_json = {**api.parse(intent.variables_json), "first_name": "Different"}
        self.assertIn("values changed", campaigns.delivery_error(intent, template))
        intent.content = "Changed after queueing"
        self.assertIn("changed", campaigns.delivery_error(intent, template))

    def test_frozen_audience_deduplicates_the_verified_recipient(self):
        duplicate = api.create_lead("Aster", self.programme, "+919999992729", source_key=self.key + " duplicate")["name"]
        consent.verify_recipient(duplicate, consent.current_endpoint(duplicate, "SMS"), "Same fictional recipient")
        api.record_consent(duplicate, "SMS", "Grant", "Fictional evidence")
        name = campaigns.save_campaign(self.key, self.template, filters={"programme": self.programme})["name"]
        preview = campaigns.preview_campaign(name)
        self.assertEqual((preview["eligible_count"], preview["excluded_count"]), (1, 1))
        self.assertTrue(any("same verified recipient" in item["decision_reason"] for item in preview["items"]))
        added_later = api.create_lead("Thistle", self.programme, "+919999992730", source_key=self.key + " later")["name"]
        consent.verify_recipient(added_later, consent.current_endpoint(added_later, "SMS"), "Fictional recipient")
        api.record_consent(added_later, "SMS", "Grant", "Fictional evidence")
        frappe.set_user(self.reviewer)
        campaigns.approve_campaign(name, preview["snapshot_hash"])
        campaigns.dispatch_campaign(name)
        self.assertEqual(frappe.db.count("UC Outbox", {"campaign": name}), 1)
        self.assertFalse(frappe.db.exists("UC Outbox", {"campaign": name, "lead": added_later}))

    def test_outbox_rechecks_withdrawal_after_queueing(self):
        name = self.save()
        preview = campaigns.preview_campaign(name)
        frappe.set_user(self.reviewer)
        campaigns.approve_campaign(name, preview["snapshot_hash"])
        campaigns.dispatch_campaign(name)
        intent = frappe.db.get_value("UC Outbox", {"campaign": name}, "name")
        api.record_consent(self.lead, "SMS", "Revoke", "Fictional withdrawal after queueing")
        self.assertEqual(dispatch_intent(intent), "Suppressed")
        self.assertEqual(campaigns.get_campaign(name)["delivery"]["counts"]["Excluded"], 1)
        self.assertFalse(frappe.db.exists("UC Dispatch Attempt", {"outbox": intent}))

    def test_approval_and_completion_notifications_are_idempotent(self):
        name = self.save()
        preview = campaigns.preview_campaign(name)
        for _ in range(2):
            campaigns.request_approval(name, preview["snapshot_hash"])
        notifications = {"app": "university_communications", "document_type": "UC Campaign", "document_name": name}
        requested = frappe.get_all("Notification Log", filters={**notifications, "title": "Campaign approval requested"},
                                   pluck="for_user")
        self.assertEqual(requested.count(self.reviewer), 1)
        self.assertNotIn("Administrator", requested)
        frappe.set_user(self.reviewer)
        campaigns.approve_campaign(name, preview["snapshot_hash"])
        campaigns.dispatch_campaign(name)
        intent = frappe.db.get_value("UC Outbox", {"campaign": name}, "name")
        frappe.db.set_value("UC Outbox", intent, "state", "Delivered")
        for _ in range(2):
            campaigns.sweep_scheduled()
        completed = frappe.get_all("Notification Log", filters={**notifications, "title": "Campaign completed"}, pluck="for_user")
        self.assertEqual(completed, ["Administrator"])
        self.assertTrue(campaigns.get_campaign(name)["campaign"]["completed_at"])
