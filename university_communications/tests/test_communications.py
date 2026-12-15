"""Run on a disposable Frappe test site with CRM and this app installed."""
from datetime import timedelta
from unittest.mock import patch
import uuid
import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime
from university_communications import activity, api, assignments, calls, campaigns, consent, developer, diagnostics, native, search, sms, whatsapp, whatsapp_media
from university_communications.dispatch import dispatch_intent, sweep
from university_communications.events import apply_receipt, emit_dummy_receipt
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
        self.unlinked_calls = []
        self.reference_docs = []
        frappe.set_user(self.users[0])
        self.lead = api.create_lead("Test", "B.Tech", "+919999999999", source_key=self.prefix)["name"]
        self.created_leads.append(self.lead)
        for channel in ("WhatsApp", "SMS", "Voice"):
            consent.verify_recipient(self.lead, consent.current_endpoint(self.lead, channel), "Fictional test recipient")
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
        for name in self.unlinked_calls:
            frappe.db.delete("UC Access Audit", {"target_name": name})
            frappe.delete_doc("CRM Call Log", name, ignore_permissions=True, force=True)
        for doctype, name in reversed(self.reference_docs):
            frappe.db.delete("UC Access Audit", {"target_name": name})
            frappe.delete_doc(doctype, name, ignore_permissions=True, force=True)
        frappe.db.commit()

    def send(self, **kwargs):
        args = dict(lead=self.lead, channel="WhatsApp", idempotency_key=self.prefix, template=self.template)
        args.update(kwargs)
        return api.send_message(**args)

    def incoming(self, lead, content, key=None):
        user = frappe.session.user
        try:
            frappe.set_user(self.users[2])
            return api.simulate_incoming(lead, content, key)
        finally:
            frappe.set_user(user)

    def test_site_demo_mode_is_required_at_intake_and_dispatch(self):
        queued = self.send()["name"]
        with patch.dict(frappe.conf, {"uc_demo_enabled": 0}):
            self.assertEqual(api.bootstrap()["mode"], "Disabled")
            with self.assertRaises(frappe.ValidationError):
                self.send(idempotency_key=self.prefix + ":disabled")
            with self.assertRaises(frappe.PermissionError):
                self.incoming(self.lead, "Fictional reply")
            self.assertEqual(dispatch_intent(queued), "Suppressed")
            self.assertFalse(frappe.db.exists("UC Dispatch Attempt", {"outbox": queued}))

    def test_manager_callback_and_reconciliation_leave_distinct_records(self):
        intent = self.send()["name"]
        dispatch_intent(intent)
        with self.assertRaises(frappe.PermissionError):
            api.simulate_receipt(intent, "Delivered")
        timeout = self.send(idempotency_key=self.prefix + ":timeout", scenario="Timeout")["name"]
        dispatch_intent(timeout)
        frappe.set_user(self.users[2])
        with self.assertRaises(frappe.ValidationError):
            api.simulate_receipt(intent, "Completed")
        self.assertEqual(api.simulate_receipt(intent, "Delivered")["state"], "Delivered")
        self.assertTrue(api.simulate_receipt(intent, "Delivered")["duplicate"])
        self.assertEqual(api.simulate_receipt(timeout, "Failed")["state"], "Failed")
        self.assertTrue(api.simulate_receipt(timeout, "Failed")["duplicate"])
        self.assertEqual(frappe.db.get_value("UC Provider Event", {"outbox": timeout}, "event_type"), "Reconciliation")
        self.assertEqual(frappe.db.count("UC Access Audit", {"target_name": timeout, "action": "Communication reconciled"}), 1)

    def test_diagnostics_observe_queue_attempts_and_callbacks_with_manager_scope(self):
        intent = self.send()["name"]
        for user in (*self.users[:2], "Guest"):
            frappe.set_user(user)
            for endpoint, args in ((diagnostics.health, ()), (diagnostics.requests, ()), (diagnostics.lifecycle, (intent,))):
                with self.assertRaises(frappe.PermissionError):
                    endpoint(*args)
        frappe.set_user(self.users[2])
        account, = [row for row in diagnostics.health()["accounts"] if row.channel == "WhatsApp"]
        self.assertGreaterEqual(account.queued, 1)
        self.assertIn(intent, [row.name for row in diagnostics.requests()["items"]])
        dispatch_intent(intent)
        emit_dummy_receipt(intent)
        detail = diagnostics.lifecycle(intent)
        self.assertEqual(detail["state"], "Delivered")
        self.assertEqual(detail["attempts"][0].outcome, "Accepted")
        self.assertEqual({row.normalized_status for row in detail["events"]}, {"Sent", "Delivered"})
        self.assertNotIn("content", detail)
        self.assertNotIn("variables_json", detail)
        cancelled = self.send(idempotency_key=self.prefix + ":cancelled")["name"]
        api.cancel_intent(cancelled)
        self.assertEqual(diagnostics.lifecycle(cancelled)["reason"], "Cancelled before dispatch.")

    def test_private_lead_attachment_follows_reassignment(self):
        self.incoming(self.lead, "Please share the sample image.")
        attachment = whatsapp_media.attach(self.lead, self.prefix + ".png", "iVBORw0KGgo=")
        file = frappe.get_doc("File", attachment["file"])
        self.assertTrue(file.is_downloadable())
        frappe.set_user(self.users[2])
        api.update_lead(self.lead, assigned_to=self.users[1])
        frappe.set_user(self.users[0])
        self.assertFalse(file.is_downloadable())
        self.assertFalse(file.has_permission("read"))
        frappe.set_user(self.users[1])
        self.assertTrue(file.is_downloadable())

    def test_delayed_receipt_waits_for_manager_callback_without_resending(self):
        name = self.send(scenario="Delayed")["name"]
        self.assertEqual(dispatch_intent(name), "Accepted")
        emit_dummy_receipt(name)
        self.assertEqual(frappe.db.get_value("UC Outbox", name, "state"), "Accepted")
        frappe.set_user(self.users[2])
        self.assertEqual(api.simulate_receipt(name, "Delivered")["state"], "Delivered")
        self.assertEqual(api.simulate_receipt(name, "Sent")["state"], "Delivered")
        self.assertEqual(frappe.db.count("UC Dispatch Attempt", {"outbox": name}), 1)

    def test_whatsapp_signed_inbound_and_quoted_reply_are_lead_scoped(self):
        with self.assertRaises(frappe.PermissionError):
            api.simulate_incoming(self.lead, "Fictional test reply")
        incoming = self.incoming(self.lead, "Please send the checklist", self.prefix)
        self.assertEqual(incoming, self.incoming(self.lead, "Please send the checklist", self.prefix))
        result = whatsapp.conversation(self.lead, query="checklist")
        self.assertEqual(result["unread"], 1)
        item, = result["items"]
        self.assertTrue(item.provider_id.startswith("wamid."))
        whatsapp.mark_read(self.lead, item.name)
        reply = self.send(template=None, operation="Reply", content="Here is your checklist.", reply_to=item.item_key)
        self.assertEqual(dispatch_intent(reply["name"]), "Accepted")
        emit_dummy_receipt(reply["name"])
        result = whatsapp.conversation(self.lead)
        self.assertEqual(result["unread"], 0)
        self.assertEqual(result["items"][-1].quoted_message, "Please send the checklist")
        self.assertEqual(result["items"][-1].state, "Delivered")
        frappe.set_user(self.users[1])
        with self.assertRaises(frappe.PermissionError):
            whatsapp.conversation(self.lead)

    def test_whatsapp_provider_review_requires_manager_and_pending_revision(self):
        with self.assertRaises(frappe.PermissionError):
            whatsapp.review_template(self.template)
        frappe.set_user(self.users[2])
        doc = frappe.get_doc("UC Template", self.template)
        original = {key: doc.get(key) for key in ("provider_template_id", "provider_status", "approval_status")}
        try:
            self.assertEqual(whatsapp.review_template(doc.name)["status"], "PENDING")
            self.assertEqual(whatsapp.review_template(doc.name, "Rejected")["status"], "REJECTED")
            self.assertEqual(frappe.db.get_value("UC Template", doc.name, "approval_status"), "Rejected")
            with self.assertRaises(frappe.ValidationError):
                whatsapp.review_template(doc.name, "Approved")
            whatsapp.review_template(doc.name)
            self.assertEqual(whatsapp.review_template(doc.name, "Approved")["status"], "APPROVED")
        finally:
            frappe.db.set_value("UC Template", doc.name, original)
            frappe.db.delete("UC Access Audit", {"target_name": doc.name, "action": "WhatsApp template reviewed"})

    def test_whatsapp_attachment_dispatch_and_private_download(self):
        self.incoming(self.lead, "Please send the fictional brochure", self.prefix)
        attachment = whatsapp_media.attach(self.lead, self.prefix + ".png",
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO7+X5sAAAAASUVORK5CYII=")
        try:
            queued = self.send(template=None, operation="Reply", attachment=attachment["file"])
            self.assertEqual(dispatch_intent(queued["name"]), "Accepted")
            shown = whatsapp.conversation(self.lead)["items"][-1]
            self.assertEqual(shown.media["kind"], "image")
            whatsapp_media.download(queued["name"])
            self.assertEqual(frappe.local.response["content_type"], "image/png")
            frappe.set_user(self.users[1])
            with self.assertRaises(frappe.PermissionError):
                whatsapp_media.download(queued["name"])
        finally:
            frappe.set_user("Administrator")
            frappe.delete_doc("File", attachment["file"], ignore_permissions=True)

    def test_sms_preview_and_retry_of_a_confirmed_rejection(self):
        template = frappe.db.get_value("UC Template", {"template_revision_key": "follow-up-sms-en-v1"})
        preview = sms.preview(self.lead, template)
        self.assertEqual(preview["recipient"], "+919999999999")
        self.assertEqual(preview["sender"], "DEMO")
        with self.assertRaisesRegex(frappe.ValidationError, "SMS preview changed"):
            self.send(channel="SMS", template=template, preview_key="stale")
        rejected = self.send(channel="SMS", template=template, scenario="Rejected",
                             expected_endpoint=preview["endpoint"], preview_key=preview["preview_key"])["name"]
        self.assertEqual(dispatch_intent(rejected), "Failed")
        self.assertTrue(sms.history(self.lead)["items"][0].can_retry)
        retried = sms.retry(rejected)
        self.assertEqual(sms.retry(rejected)["name"], retried["name"])
        self.assertEqual(retried["content"], preview["body"])
        timeout = self.send(channel="SMS", template=template, scenario="Timeout",
                            idempotency_key=self.prefix + "-timeout")["name"]
        self.assertEqual(dispatch_intent(timeout), "Unknown")
        with self.assertRaises(frappe.ValidationError):
            sms.retry(timeout)

    def test_corrected_recipient_requires_fresh_verification_and_consent(self):
        previous = consent.current_endpoint(self.lead, "WhatsApp")
        queued = self.send()["name"]
        with self.assertRaises(frappe.PermissionError):
            consent.correct_recipient(self.lead, "WhatsApp", previous, "+919000000005", "Test correction")
        frappe.set_user(self.users[2])
        corrected = consent.correct_recipient(self.lead, "WhatsApp", previous, "+919000000005", "Test correction")["name"]
        frappe.set_user(self.users[0])
        self.assertEqual(frappe.db.get_value("UC Outbox", queued, "state"), "Suppressed")
        with self.assertRaises(frappe.ValidationError):
            api.record_consent(self.lead, "WhatsApp", "Grant", "Recorded permission")
        consent.verify_recipient(self.lead, corrected, "Confirmed independently")
        with self.assertRaises(frappe.ValidationError):
            self.send(idempotency_key=self.prefix + "-without-grant")
        api.record_consent(self.lead, "WhatsApp", "Grant", "Permission for this number", source="Fictional intake form")
        with self.assertRaises(frappe.ValidationError):
            self.send(idempotency_key=self.prefix + "-old-endpoint", expected_endpoint=previous)
        self.assertEqual(self.send(idempotency_key=self.prefix + "-with-grant")["state"], "Queued")
        self.assertEqual([row.phone_e164 for row in consent.history(self.lead, "WhatsApp")], ["+919000000005", "+919999999999"])

    def test_activity_uses_deterministic_ties_and_lead_permissions(self):
        notes = [api.add_note(self.lead, text)["name"] for text in ("First note", "Second note")]
        timestamp = now_datetime()
        for note in notes:
            frappe.db.set_value("Comment", note, "creation", timestamp)
        self.assertEqual([row.document for row in activity.timeline(self.lead, kind="Note", actor=self.users[0])["items"]],
                         sorted(notes, reverse=True))
        self.assertEqual(activity.timeline(self.lead, kind="Note", actor="wrong@example.test")["items"], [])
        frappe.set_user(self.users[1])
        with self.assertRaises(frappe.PermissionError):
            activity.timeline(self.lead)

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
        with self.assertRaises(frappe.ValidationError):
            self.send(idempotency_key=self.prefix + "-after-revocation")
        endpoint = next(row for row in api.lead_detail(self.lead)["endpoints"] if row.channel == "WhatsApp")
        self.assertEqual(endpoint.consent_state, "Revoked")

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
        def operations():
            return next(row.operations for row in consent.summaries(self.lead) if row.channel == "WhatsApp")

        self.assertTrue(operations()["template"]["allowed"])
        self.assertEqual(operations()["text"]["reason_code"], "WINDOW_CLOSED")
        endpoint = consent.current_endpoint(self.lead, "WhatsApp")
        frappe.db.set_value("UC Endpoint", endpoint, "last_customer_message_at", now_datetime() - timedelta(hours=24))
        self.assertFalse(operations()["text"]["allowed"])
        with self.assertRaises(frappe.ValidationError):
            self.send(template=None, operation="Reply", content="Hello")
        self.incoming(self.lead, "Hello")
        self.assertTrue(operations()["attachment"]["allowed"])
        self.assertEqual(self.send(template=None, operation="Reply", content="Hello")["state"], "Queued")
        self.incoming(self.lead, "STOP")
        self.assertFalse(operations()["template"]["allowed"])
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
        self.assertFalse(calls.history(self.lead)["native_logs"])

    def test_native_exotel_history_is_lead_scoped(self):
        log = frappe.get_doc({
            "doctype": "CRM Call Log", "id": self.prefix, "type": "Outgoing",
            "telephony_medium": "Exotel", "status": "Completed", "medium": "+919999999998",
            "from": "+919999999998", "to": "+919999999999",
            "reference_doctype": "CRM Lead", "reference_docname": self.lead,
        }).insert(ignore_permissions=True)
        result = calls.history(self.lead)
        self.assertEqual([row.name for row in result["native_logs"]], [log.name])
        self.assertFalse(result["items"])
        frappe.set_user(self.users[1])
        with self.assertRaises(frappe.PermissionError):
            calls.history(self.lead)

    def test_native_whatsapp_templates_use_upstream_permissions(self):
        installed = "frappe_whatsapp" in frappe.get_installed_apps()
        self.assertEqual(native.provider_tools()["whatsapp_templates"],
                         installed and frappe.has_permission("WhatsApp Templates", "read"))
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            native.whatsapp_templates()
        if not installed:
            return
        frappe.set_user("Administrator")
        for status in ("APPROVED", "PENDING"):
            name = f"{self.prefix}-{status}"
            template = frappe.get_doc({
                "doctype": "WhatsApp Templates", "name": name, "template_name": name,
                "template": "Fictional admissions template", "status": status, "for_doctype": "CRM Lead",
            })
            # The catalogue reads upstream records without asking Meta to create a template.
            template.db_insert()
        try:
            self.assertEqual([row.name for row in native.whatsapp_templates(self.prefix)["items"]],
                             [f"{self.prefix}-APPROVED"])
        finally:
            frappe.db.delete("WhatsApp Templates", {"template_name": ["in", [f"{self.prefix}-APPROVED", f"{self.prefix}-PENDING"]]})

    def test_demo_blocks_native_whatsapp_send_through_inactive_account(self):
        if "frappe_whatsapp" not in frappe.get_installed_apps():
            self.skipTest("Requires the optional Frappe WhatsApp app")

        frappe.set_user("Administrator")
        with patch.dict(frappe.conf, {"uc_demo_enabled": 1}):
            account = frappe.get_doc({
                "doctype": "WhatsApp Account", "account_name": self.prefix, "status": "Inactive",
                "url": "https://provider.example.invalid", "token": "synthetic-test-credential",
                "version": "v22.0", "phone_id": "1234",
            }).insert()
            self.reference_docs.append((account.doctype, account.name))
            message = frappe.get_doc({
                "doctype": "WhatsApp Message", "type": "Outgoing", "content_type": "text",
                "to": "+919999999999", "message": "Synthetic message", "whatsapp_account": account.name,
            })
            with patch(f"{type(message).__module__}.make_post_request", return_value={"messages": [{"id": "synthetic"}]}) as post:
                with self.assertRaisesRegex(frappe.ValidationError, "communication workspace for simulations"):
                    message.send_outgoing()
                post.assert_not_called()
        with patch.dict(frappe.conf, {"uc_demo_enabled": 0}):
            self.assertEqual(account.get_password("token"), "synthetic-test-credential")

    def test_manager_assignment_revokes_original_access(self):
        frappe.set_user(self.users[2])
        api.update_lead(self.lead, assigned_to=self.users[1])
        frappe.set_user(self.users[0])
        with self.assertRaises(frappe.PermissionError):
            api.lead_detail(self.lead)

    def test_distribution_revalidates_selected_owners_and_transfers_followups(self):
        api.add_note(self.lead, "Schedule a callback", now_datetime() + timedelta(days=1))
        with self.assertRaises(frappe.PermissionError):
            assignments.preview([self.lead])
        frappe.set_user(self.users[2])
        first = assignments.preview([self.lead], strategy="selective", counsellor=self.users[1])
        api.update_lead(self.lead, assigned_to=self.users[2])
        self.assertIn(self.lead, [row.name for row in api.list_leads(assignment="intake")["items"]])
        with self.assertRaises(frappe.ValidationError):
            assignments.distribute([self.lead], first["preview_hash"], strategy="selective", counsellor=self.users[1])
        second = assignments.preview([self.lead], strategy="selective", counsellor=self.users[1])
        result = assignments.distribute([self.lead], second["preview_hash"], strategy="selective", counsellor=self.users[1])
        self.assertEqual(result["assigned"], 1)
        self.assertEqual(frappe.db.get_value("CRM Lead", self.lead, "lead_owner"), self.users[1])
        self.assertEqual(frappe.db.get_value("ToDo", {"reference_name": self.lead, "uc_follow_up": 1}, "allocated_to"), self.users[1])
        self.assertNotIn(self.lead, [row.name for row in api.list_leads(assignment="intake")["items"]])

    def test_connected_call_wrap_up_creates_one_callback_and_a_playback_sample(self):
        name = self.send(channel="Voice", template=None, operation="Call", scenario="Connected")["name"]
        self.assertEqual(dispatch_intent(name), "Accepted")
        emit_dummy_receipt(name)
        record = calls.status(name)
        self.assertEqual(record["state"], "In Progress")
        self.assertEqual(record["recording"], "Pending")
        calls.end(name)
        calls.end(name)
        call = record["call_log"]
        due = (now_datetime() + timedelta(days=1)).isoformat(sep=" ")
        calls.wrap_up(call, "Callback requested", "Send application checklist.", due)
        calls.wrap_up(call, "Callback requested", "Send application checklist.", due)
        history = calls.history(self.lead)["items"]
        self.assertEqual(history[0]["outcome"], "Callback requested")
        self.assertEqual(history[0]["recording"], "Ready")
        self.assertIn("Send application checklist.", history[0]["note"])
        self.assertEqual(frappe.db.count("ToDo", {"reference_name": self.lead, "uc_follow_up": 1}), 1)
        frappe.set_user(self.users[1])
        with self.assertRaises(frappe.PermissionError):
            calls.recording(call)

    def test_active_call_is_restored_per_agent_and_blocks_parallel_voice_commands(self):
        args = {"channel": "Voice", "template": None, "operation": "Call", "scenario": "Connected"}
        intent = self.send(**args)["name"]
        self.assertEqual(self.send(**args)["name"], intent)
        self.assertEqual(calls.active_call()["record"]["intent"], intent)
        with self.assertRaises(frappe.ValidationError):
            self.send(**args, idempotency_key=self.prefix + "-another")
        frappe.set_user(self.users[1])
        self.assertIsNone(calls.active_call()["record"])
        frappe.set_user(self.users[0])
        dispatch_intent(intent)
        emit_dummy_receipt(intent)
        self.assertEqual(calls.active_call()["record"]["state"], "In Progress")
        calls.end(intent)
        self.assertIsNone(calls.active_call()["record"])

    def test_inbound_ringing_uses_the_recipient_agent_console(self):
        frappe.set_user(self.users[2])
        inbound = calls.simulate_inbound("+919999999999", self.prefix, "Ringing")
        frappe.set_user(self.users[0])
        name = inbound["call_log"]
        self.assertEqual(calls.active_call()["record"]["state"], "Ringing")
        self.assertEqual(calls.inbound_action(name, "Answer")["state"], "In Progress")
        self.assertEqual(calls.inbound_action(name, "End")["recording"], "Ready")
        self.assertIsNone(calls.active_call()["record"])

    def test_busy_owner_waits_and_is_offered_call_when_free(self):
        intent = self.send(channel="Voice", template=None, operation="Call", scenario="Connected")["name"]
        frappe.set_user(self.users[2])
        inbound = calls.simulate_inbound("+919999999999", self.prefix, "Ringing")
        self.assertEqual(inbound["state"], "Waiting")
        frappe.set_user(self.users[1])
        self.assertFalse(calls.call_center()["waiting"])
        with self.assertRaises(frappe.PermissionError):
            calls.inbound_action(inbound["call_log"], "Answer")
        frappe.set_user(self.users[0])
        self.assertEqual(calls.call_center()["waiting"][0].name, inbound["call_log"])
        api.cancel_intent(intent)
        calls.sweep_waiting()
        self.assertFalse(calls.call_center()["waiting"])
        self.assertEqual(calls.call_center()["active"][0]["id"], inbound["call_log"])
        name = inbound["call_log"]
        self.assertEqual(calls.inbound_action(name, "Answer")["state"], "In Progress")
        self.assertEqual(calls.inbound_action(name, "Answer")["state"], "In Progress")
        calls.inbound_action(name, "End")
        self.assertEqual(calls.call_center()["wrap_up"][0]["call_log"], name)

    def test_unlinked_call_is_available_only_to_its_agent_for_intake(self):
        frappe.set_user(self.users[2])
        inbound = calls.simulate_inbound("+910000000042", self.prefix, "Ringing")
        name = inbound["call_log"]
        self.unlinked_calls.append(name)
        self.assertIsNone(inbound["lead"])
        self.assertEqual(inbound["state"], "Ringing")
        agent = frappe.db.get_value("CRM Call Log", name, "receiver")
        frappe.set_user(next(user for user in self.users[:2] if user != agent))
        self.assertFalse(calls.call_center()["active"])
        with self.assertRaises(frappe.PermissionError):
            calls.inbound_action(name, "Answer")
        with self.assertRaises(frappe.PermissionError):
            calls.draft(name)
        frappe.set_user(agent)
        self.assertEqual(calls.call_center()["active"][0]["recipient"], "Number ending in 0042")
        calls.inbound_action(name, "Answer")
        self.assertEqual(calls.save_draft(name, 0, {"note": "Intake draft"})["revision"], 1)
        self.assertEqual(calls.draft(name)["values"]["note"], "Intake draft")
        with self.assertRaisesRegex(frappe.ValidationError, "changed in another tab"):
            calls.save_draft(name, 0, {"note": "Replaced by a different tab"})
        calls.inbound_action(name, "End")
        self.assertTrue(calls.wrap_up(name, "Other", "Fictional intake note."))
        self.assertEqual(frappe.db.get_value("CRM Call Log", name, "uc_intake_note"), "Fictional intake note.")
        self.assertFalse(calls.call_center()["wrap_up"])
        self.assertFalse(calls.draft(name)["values"])

    def test_inbox_search_and_api_reference_follow_workspace_access(self):
        self.incoming(self.lead, "Fictional inbox fixture")
        self.assertIn(self.lead, [row["id"] for row in search.results(self.lead)["items"]])
        self.assertIn(self.lead, [row.lead for row in whatsapp.inbox()["items"]])
        frappe.set_user(self.users[1])
        self.assertNotIn(self.lead, [row["id"] for row in search.results(self.lead)["items"]])
        self.assertNotIn(self.lead, [row.lead for row in whatsapp.inbox()["items"]])
        with self.assertRaises(frappe.PermissionError):
            developer.contract()
        frappe.set_user(self.users[2])
        self.assertIn("/api/method/university_communications.calls.call_center", developer.contract()["paths"])

    def test_command_palette_finds_ranked_records_and_scoped_activity(self):
        phrase = f"Palette note {self.prefix}"
        note = api.add_note(self.lead, phrase)["name"]
        phone = "+91 (999) 999-9999"
        self.assertEqual(search.results(phone, entity="leads")["items"][0]["id"], self.lead)
        state = search.palette(frappe.as_json([self.lead]))
        self.assertEqual([row["id"] for row in state["recent"]], [self.lead])
        matches = search.results(phrase[:45], entity="activity")["items"]
        self.assertEqual(matches[0]["anchor"], "note-" + note)
        self.assertIn("Palette note", matches[0]["snippet"])
        focused = activity.timeline(self.lead, focus=matches[0]["anchor"])["items"]
        self.assertEqual([row.document for row in focused], [note])
        frappe.set_user(self.users[1])
        self.assertEqual(search.results(phrase[:45], entity="activity")["items"], [])
        self.assertEqual(search.palette(frappe.as_json([self.lead]))["recent"], [])

    def test_inbound_routes_to_active_owner_and_deduplicates_provider_event(self):
        with self.assertRaises(frappe.PermissionError):
            calls.simulate_inbound("+919999999999", self.prefix)
        frappe.set_user(self.users[2])
        route = calls.simulate_inbound("+919999999999", self.prefix)
        self.assertEqual(route["route"], "Assigned counsellor")
        self.assertEqual(route["lead"], self.lead)
        self.assertEqual(calls.simulate_inbound("+919999999999", self.prefix), route)
        self.assertEqual(len(calls.history(self.lead)["items"]), 1)
        unknown = calls.simulate_inbound("+919000000000", self.prefix + "-unknown")
        self.unlinked_calls.append(unknown["call_log"])
        self.assertIsNone(unknown["lead"])
        self.assertIn(unknown["call_log"], [row["id"] for row in calls.history()["items"]])
        frappe.set_user(self.users[0])
        self.assertNotIn(unknown["call_log"], [row["id"] for row in calls.history()["items"]])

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

    def test_performance_keeps_attributed_activity_after_lead_reassignment(self):
        from university_communications import performance

        api.update_lead(self.lead, stage="Application")
        self.send()
        due = now_datetime() + timedelta(days=1)
        api.add_note(self.lead, "Captured a callback.", due)
        task = frappe.db.get_value("ToDo", {"reference_name": self.lead, "uc_follow_up": 1})
        api.complete_task(task)
        api.complete_task(task)
        frappe.set_user(self.users[2])
        api.update_lead(self.lead, assigned_to=self.users[1])
        received = frappe.db.get_value("UC Access Audit", {"lead": self.lead, "action": "Lead assigned"})
        now = now_datetime()
        frappe.db.set_value("UC Access Audit", received, "occurred_at", now - timedelta(minutes=12))
        frappe.set_user(self.users[1])
        outbound = self.send(idempotency_key="after-handoff")["name"]
        frappe.db.set_value("UC Outbox", outbound, {"creation": now, "state": "Accepted"})
        frappe.set_user(self.users[2])
        start = (now_datetime().date() - timedelta(days=1)).isoformat()
        end = now_datetime().date().isoformat()
        report = performance.report(start, end, self.users[0])
        mine = report["person"]
        self.assertEqual(mine["portfolio"]["assigned"], 0)
        self.assertEqual(mine["activity"]["applications"], 1)
        self.assertEqual(mine["activity"]["messages"], 1)
        self.assertEqual(mine["activity"]["on_time"], 1)
        receiver = next(row for row in report["team"] if row["name"] == self.users[1])
        self.assertEqual(receiver["activity"]["first_outreach_minutes"], 12)
        self.assertIn(self.lead, [row["lead"] for row in report["recent"]])
        frappe.set_user(self.users[0])
        self.assertNotIn(self.lead, [row["lead"] for row in performance.report(start, end)["recent"]])
        with self.assertRaises(frappe.PermissionError):
            performance.report(start, end, self.users[1])

    def test_performance_flags_are_private_until_shared_with_the_recipient(self):
        from university_communications import performance

        today = now_datetime().date().isoformat()
        frappe.set_user(self.users[2])
        reviews = []
        try:
            for visibility in ["Managers only", "Shared"]:
                row = performance.save_review(self.users[0], "Flag", "Follow-ups",
                                              self.prefix, "Review callback backlog.", today, today, visibility)
                reviews.append(row["name"])
            self.assertEqual(len(performance.reviews(self.users[0])["items"]), 2)
            frappe.set_user(self.users[0])
            self.assertEqual([r["name"] for r in performance.reviews()["items"]], reviews[1:])
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("UC Performance Review", reviews[1]).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                performance.resolve_flag(reviews[1], "Completed")
            frappe.set_user(self.users[1])
            self.assertEqual(performance.reviews()["items"], [])
            frappe.set_user(self.users[2])
            performance.resolve_flag(reviews[1], "Backlog cleared")
            shared = next(row for row in performance.reviews(self.users[0])["items"] if row["name"] == reviews[1])
            self.assertEqual(shared["state"], "Resolved")
        finally:
            frappe.set_user("Administrator")
            for name in reviews:
                frappe.db.delete("UC Access Audit", {"target_name": name})
                frappe.db.delete("UC Performance Review", {"name": name})

    def test_reference_opens_at_lead_programme_and_hides_unpublished_material(self):
        from university_communications import knowledge

        frappe.set_user(self.users[2])
        programme = knowledge.save_programme("B.Tech", "B.Tech", "Engineering")["name"]
        self.reference_docs.append(("UC Programme", programme))
        saved = []
        for state in ("Published", "Draft"):
            item = knowledge.save_resource(f"{state} checklist", "FAQ", self.prefix, programme=programme, state=state)
            self.reference_docs.append(("UC Reference Resource", item["name"]))
            saved.append(item["name"])
        frappe.set_user(self.users[0])
        view = knowledge.library(self.lead, search=self.prefix)
        self.assertEqual(view["selected_programme"], programme)
        self.assertEqual([row["name"] for row in view["items"]], saved[:1])
        with self.assertRaises(frappe.PermissionError):
            knowledge.library(manage=1)
        with self.assertRaises(frappe.PermissionError):
            knowledge.save_resource("Unofficial guide", "FAQ", "Do not publish")

    def test_resource_sharing_rechecks_window_access_and_public_revision(self):
        from university_communications import knowledge

        frappe.set_user(self.users[2])
        arguments = dict(title="Fictional brochure", kind="Brochure", body="Internal talking points",
                         shareable=1, share_text="Admissions overview", url="https://example.org/brochure.pdf", state="Published")
        resource = knowledge.save_resource(**arguments)["name"]
        self.reference_docs.append(("UC Reference Resource", resource))
        frappe.set_user(self.users[0])
        preview = next(row for row in knowledge.library(self.lead)["items"] if row["name"] == resource)
        with self.assertRaises(frappe.ValidationError):
            knowledge.share(self.lead, resource, preview["share_version"], self.prefix)
        self.incoming(self.lead, "Please share the brochure.")
        intent = knowledge.share(self.lead, resource, preview["share_version"], self.prefix)
        retry = knowledge.share(self.lead, resource, preview["share_version"], self.prefix)
        self.assertEqual(intent["name"], retry["name"])
        self.assertEqual(intent["content"], "Admissions overview\n\nhttps://example.org/brochure.pdf")
        frappe.set_user(self.users[2])
        knowledge.save_resource(name=resource, **{**arguments, "share_text": "Updated brochure information"})
        with self.assertRaises(frappe.ValidationError):
            knowledge.share(self.lead, resource, preview["share_version"], self.prefix + "-stale")
        self.assertEqual(dispatch_intent(intent["name"]), "Suppressed")

    def test_personal_reference_notes_are_visible_and_editable_only_to_the_author(self):
        from university_communications import knowledge

        note = knowledge.save_note("My checklist", "Ask about preferred start dates.")["name"]
        self.reference_docs.append(("UC Personal Reference Note", note))
        self.assertEqual([row["name"] for row in knowledge.notes()["items"]], [note])
        for user in self.users[1:]:
            frappe.set_user(user)
            self.assertEqual(knowledge.notes()["items"], [])
            self.assertFalse(frappe.get_list("UC Personal Reference Note", filters={"name": note}))
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("UC Personal Reference Note", note).check_permission("read")
            with self.assertRaises(frappe.PermissionError):
                knowledge.save_note("Edited", "Edited", name=note)
