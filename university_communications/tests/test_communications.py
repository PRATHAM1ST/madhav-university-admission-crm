"""Run on a disposable Frappe test site with CRM and this app installed."""
from datetime import timedelta
from unittest.mock import patch
import uuid
import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime
from university_communications import api, campaigns
from university_communications.dispatch import dispatch_intent, sweep
from university_communications.events import apply_receipt
from university_communications.install import seed_configuration


class TestCommunications(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        seed_configuration()
        self.users = ["uc.test.one@example.test", "uc.test.two@example.test", "uc.test.manager@example.test"]
        for i, user in enumerate(self.users):
            if not frappe.db.exists("User", user):
                d = frappe.get_doc({"doctype": "User", "email": user, "first_name": "Test " + str(i), "enabled": 1, "send_welcome_email": 0}).insert(ignore_permissions=True)
                d.add_roles("Admissions Manager" if i == 2 else "Admissions Counsellor", "Sales Manager" if i == 2 else "Sales User")
        self.prefix = "test-" + str(uuid.uuid4())
        self.created_leads = []
        frappe.set_user(self.users[0])
        self.lead = api.create_lead("Test", "B.Tech", "+919999999999", source_key=self.prefix)["name"]
        self.created_leads.append(self.lead)
        for channel in ("WhatsApp", "SMS", "Voice"):
            api.record_consent(self.lead, channel, "Grant", "Synthetic test evidence")
        self.template = frappe.db.get_value("UC Template", {"template_revision_key": "campus-visit-en-v1"})
        # Keep queue publication isolated from deterministic test execution. SQL and
        # provider/permission paths are real; worker behavior is tested separately.
        self.enqueue_patch = patch("frappe.enqueue")
        self.enqueue = self.enqueue_patch.start()

    def tearDown(self):
        self.enqueue_patch.stop()
        frappe.set_user("Administrator")
        # dispatch commits intentionally. Remove only records created by this test.
        for lead in self.created_leads:
            calls = frappe.get_all("CRM Call Log", filters={"reference_docname": lead}, pluck="name")
            for dt in ("UC Recording Asset", "UC Provider Event", "UC Dispatch Attempt", "UC Consent Event", "UC Suppression", "UC Access Audit", "UC Campaign Recipient", "UC Outbox", "UC Endpoint"):
                frappe.db.delete(dt, {"lead": lead})
            for name in calls:
                frappe.delete_doc("CRM Call Log", name, ignore_permissions=True, force=True)
            frappe.db.delete("ToDo", {"reference_type": "CRM Lead", "reference_name": lead})
            frappe.delete_doc("CRM Lead", lead, ignore_permissions=True, force=True)
        frappe.db.delete("UC Campaign", {"title": self.prefix})
        frappe.db.commit()

    def send(self, **kwargs):
        args = dict(lead=self.lead, channel="WhatsApp", idempotency_key=self.prefix, template=self.template)
        args.update(kwargs)
        return api.send_message(**args)

    def test_duplicate_command_and_conflicting_payload(self):
        one = self.send()
        two = self.send()
        self.assertEqual(one["name"], two["name"])
        self.assertEqual(frappe.db.count("UC Outbox", {"lead": self.lead}), 1)
        with self.assertRaises(frappe.ValidationError):
            self.send(scenario="Timeout")

    def test_unassigned_reads_lists_and_raw_document_access(self):
        self.send()
        frappe.set_user(self.users[1])
        with self.assertRaises(frappe.PermissionError):
            api.lead_detail(self.lead)
        with self.assertRaises(frappe.PermissionError):
            frappe.get_doc("CRM Lead", self.lead).check_permission("read")
        self.assertFalse(frappe.get_list("UC Outbox", filters={"lead": self.lead}))
        self.assertFalse(frappe.get_list("CRM Lead", filters={"name": self.lead}))
        with self.assertRaises(frappe.PermissionError):
            self.send(idempotency_key="other")

    def test_raw_assignment_cannot_bypass_manager(self):
        doc = frappe.get_doc("CRM Lead", self.lead)
        doc.lead_owner = self.users[1]
        with self.assertRaises(frappe.PermissionError):
            doc.save()

    def test_counsellor_cannot_write_outbox_directly(self):
        outbox = frappe.get_doc("UC Outbox", self.send()["name"])
        outbox.state = "Delivered"
        with self.assertRaises(frappe.PermissionError):
            outbox.save()
        with self.assertRaises(frappe.PermissionError):
            api.provider_health()

    def test_revoke_after_queue_blocks_dispatch(self):
        name = self.send()["name"]
        api.record_consent(self.lead, "WhatsApp", "Revoke", "Test opt-out after queueing")
        self.assertEqual(dispatch_intent(name), "Suppressed")
        self.assertFalse(frappe.db.exists("UC Dispatch Attempt", {"outbox": name}))

    def test_recheck_paused_provider(self):
        name = self.send()["name"]
        account = frappe.db.get_value("UC Outbox", name, "provider_account")
        frappe.db.set_value("UC Provider Account", account, "enabled", 0)
        self.assertEqual(dispatch_intent(name), "Suppressed")
        frappe.db.set_value("UC Provider Account", account, "enabled", 1)

    def test_template_mutation_blocks_queued_send(self):
        name = self.send()["name"]
        old = frappe.db.get_value("UC Template", self.template, "body")
        frappe.db.set_value("UC Template", self.template, "body", old + " changed")
        self.assertEqual(dispatch_intent(name), "Suppressed")
        frappe.db.set_value("UC Template", self.template, "body", old)

    def test_timeout_has_one_attempt_and_can_reconcile(self):
        name = self.send(scenario="Timeout")["name"]
        self.assertEqual(dispatch_intent(name), "Unknown")
        self.assertEqual(dispatch_intent(name), "Unknown")
        sweep()
        self.assertEqual(frappe.db.count("UC Dispatch Attempt", {"outbox": name}), 1)
        self.assertEqual(apply_receipt(name, "Delivered", "resolution:" + self.prefix)["state"], "Delivered")

    def test_receipt_deduplication_and_ordering(self):
        name = self.send()["name"]
        self.assertEqual(dispatch_intent(name), "Accepted")
        self.assertEqual(apply_receipt(name, "Read", self.prefix)["state"], "Read")
        self.assertTrue(apply_receipt(name, "Read", self.prefix)["duplicate"])
        self.assertEqual(apply_receipt(name, "Sent", self.prefix+"sent")["state"], "Read")
        with self.assertRaises(frappe.ValidationError):
            apply_receipt(name, "Delivered", self.prefix)

    def test_closed_reply_window_and_inbound_stop(self):
        with self.assertRaises(frappe.ValidationError):
            self.send(template=None, operation="Reply", content="Hello")
        api.simulate_incoming(self.lead, "Hello")
        self.assertEqual(self.send(template=None, operation="Reply", content="Hello")["state"], "Queued")
        api.simulate_incoming(self.lead, "STOP")
        with self.assertRaises(frappe.ValidationError):
            self.send(idempotency_key="after-stop", template=None, operation="Reply", content="Hello again")

    def test_call_projection_and_recording_absence(self):
        name = self.send(channel="Voice", template=None, operation="Call")["name"]
        self.assertEqual(dispatch_intent(name), "Accepted")
        call = frappe.db.get_value("UC Outbox", name, "crm_call_log")
        self.assertTrue(call)
        apply_receipt(name, "Completed", self.prefix)
        self.assertEqual(frappe.db.get_value("CRM Call Log", call, "status"), "Completed")
        self.assertEqual(frappe.db.get_value("UC Recording Asset", {"crm_call_log": call}, "state"), "Absent")

    def test_manager_assignment_revokes_original_access(self):
        frappe.set_user(self.users[2])
        api.update_lead(self.lead, assigned_to=self.users[1])
        frappe.set_user(self.users[0])
        with self.assertRaises(frappe.PermissionError):
            api.lead_detail(self.lead)

    def test_campaign_separate_approval_and_deduplicated_audience(self):
        frappe.set_user("Administrator")
        campaign = campaigns.save_campaign(self.prefix, self.template, [self.lead, self.lead])["name"]
        preview = campaigns.preview_campaign(campaign)
        self.assertEqual(preview["eligible_count"], 1)
        with self.assertRaises(frappe.ValidationError):
            campaigns.approve_campaign(campaign, preview["snapshot_hash"])
        frappe.set_user(self.users[2])
        campaigns.approve_campaign(campaign, preview["snapshot_hash"])
        campaigns.dispatch_campaign(campaign)
        campaigns.dispatch_campaign(campaign)
        self.assertEqual(frappe.db.count("UC Outbox", {"campaign": campaign}), 1)

    def test_campaign_edit_invalidates_approval(self):
        frappe.set_user("Administrator")
        campaign = campaigns.save_campaign(self.prefix, self.template, [self.lead])["name"]
        preview = campaigns.preview_campaign(campaign)
        frappe.set_user(self.users[2])
        campaigns.approve_campaign(campaign, preview["snapshot_hash"])
        campaigns.save_campaign(self.prefix, self.template, [self.lead], name=campaign)
        with self.assertRaises(frappe.ValidationError):
            campaigns.dispatch_campaign(campaign)

    def test_expired_worker_lease_is_unknown_not_requeued(self):
        name = self.send()["name"]
        frappe.db.set_value("UC Outbox", name, {"state": "Dispatching", "lease_until": now_datetime()-timedelta(minutes=3)})
        sweep()
        self.assertEqual(frappe.db.get_value("UC Outbox", name, "state"), "Unknown")

    def test_phone_changes_cannot_send_to_old_endpoint(self):
        doc = frappe.get_doc("CRM Lead", self.lead)
        doc.mobile_no = "+919888888888"
        with self.assertRaises(frappe.ValidationError):
            doc.save()

    def test_followup_is_separate_from_assignment_and_preserves_earliest(self):
        early = now_datetime() + timedelta(days=1)
        late = now_datetime() + timedelta(days=2)
        api.add_note(self.lead, "Early follow-up", early)
        api.add_note(self.lead, "Later follow-up", late)
        detail = api.lead_detail(self.lead)
        self.assertEqual(len(detail["tasks"]), 2)
        self.assertEqual(detail["lead"]["uc_next_follow_up"], early)
        api.complete_task(detail["tasks"][0].name)
        self.assertEqual(frappe.db.get_value("CRM Lead", self.lead, "uc_next_follow_up"), late)
        assignment = frappe.db.get_value("ToDo", {"reference_type": "CRM Lead", "reference_name": self.lead, "uc_follow_up": 0})
        if assignment:
            with self.assertRaises(frappe.ValidationError):
                api.complete_task(assignment)
        self.assertEqual(frappe.db.get_value("CRM Lead", self.lead, "lead_owner"), self.users[0])
