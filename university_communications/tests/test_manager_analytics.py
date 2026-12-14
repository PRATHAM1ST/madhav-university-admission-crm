"""Exercise analytics against native Frappe records on the test site."""
from datetime import datetime, time, timedelta
from uuid import uuid4

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime

from university_communications import analytics, api
from university_communications.policy import audit


class TestManagerAnalytics(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.source = f"analytics-{uuid4().hex}"
        self.day = now_datetime().date() - timedelta(days=8)
        self.start = datetime.combine(self.day, time.min)
        self.args = {"start": self.day.isoformat(), "end": self.day.isoformat(), "source": self.source}
        self.actor = f"{self.source}@example.test"
        person = frappe.get_doc({"doctype": "User", "email": self.actor, "first_name": "Former owner",
                                 "send_welcome_email": 0}).insert(ignore_permissions=True)
        person.add_roles("Admissions Counsellor", "Sales User")

    def tearDown(self):
        frappe.set_user("Administrator")

    def lead(self, stage="New", created=None, owner=None):
        name = api.create_lead("Test", "B.Tech", "+919999999999", source=self.source,
                               source_key=uuid4().hex)["name"]
        values = {"creation": created or self.start, "uc_stage": stage, "lead_owner": owner}
        if stage == "Not interested" and frappe.db.has_column("CRM Lead", "uc_lost_reason"):
            values["uc_lost_reason"] = "Timing"
        frappe.db.set_value("CRM Lead", name, values, update_modified=False)
        return name

    def native(self, doctype, **values):
        if doctype == "UC Provider Event":
            values.setdefault("processing_state", "Processed")
        doc = frappe.get_doc({"doctype": doctype, **values})
        doc.db_insert()
        return doc.name

    def outbox(self, lead, state, minutes=0, campaign=None):
        key = uuid4().hex
        return self.native("UC Outbox", lead=lead, requested_by=self.actor, channel="WhatsApp", state=state,
                           creation=self.start + timedelta(minutes=minutes), campaign=campaign,
                           provider_account=frappe.db.get_value("UC Provider Account", {"account_key": "dummy-whatsapp"}),
                           idempotency_key=key, payload_hash=key)

    def test_period_cutoff_historical_stage_and_permission(self):
        included = self.lead("Not interested", owner="Administrator")
        self.lead(created=self.start + timedelta(days=1))
        transition = audit("Stage changed", lead=included, before_value="Application", after_value="Not interested")
        frappe.db.set_value("UC Access Audit", transition.name, "occurred_at", self.start + timedelta(days=1))
        report = analytics.dashboard(**self.args)
        self.assertEqual(report["admissions"]["total"], 1)
        self.assertEqual(report["admissions"]["started"], 1)
        self.assertEqual(report["admissions"]["lost"], 0)
        self.assertEqual(report["admissions"]["assigned"], 1)
        self.assertEqual(report["operations"]["whatsapp_delivery"], None)
        self.assertEqual([row.lead for row in analytics.drilldown("started", **self.args)["items"]], [included])
        frappe.set_user(self.actor)
        with self.assertRaises(frappe.PermissionError):
            analytics.dashboard(**self.args)
        with self.assertRaises(frappe.PermissionError):
            analytics.drilldown("total", **self.args)

    def test_message_attribution_and_receipt_deduplication(self):
        lead = self.lead("Interested", owner="Administrator")
        account = frappe.db.get_value("UC Provider Account", {"account_key": "dummy-whatsapp"})
        delivered = self.outbox(lead, "Delivered")
        self.outbox(lead, "Unknown")
        for normalized_status in ("Sent", "Delivered", "Read"):
            self.native("UC Provider Event", lead=lead, outbox=delivered, channel="WhatsApp", provider_account=account,
                        event_type="Status", event_key=uuid4().hex, normalized_status=normalized_status,
                        occurred_at=self.start + timedelta(minutes=5))
        self.native("UC Provider Event", lead=lead, channel="WhatsApp", provider_account=account,
                    event_type="Incoming", event_key=uuid4().hex, occurred_at=self.start + timedelta(minutes=3))
        report = analytics.dashboard(counsellor=self.actor, **self.args)
        self.assertEqual(report["admissions"]["total"], 0)
        self.assertEqual(report["operations"]["whatsapp_delivery"], 100)
        whatsapp = next(row for row in report["channels"] if row["channel"] == "WhatsApp")
        self.assertEqual((whatsapp["events"], whatsapp["positive"], whatsapp["unresolved"]), (2, 1, 1))
        self.assertEqual(len(analytics.drilldown("whatsapp_delivery", counsellor=self.actor, **self.args)["items"]), 1)
        self.assertEqual(report["operations"]["whatsapp_response"], 0)

        for minute in (10, 11):
            self.native("UC Provider Event", lead=lead, channel="WhatsApp", provider_account=account,
                        provider_object_id="wamid.analytics.reply", event_type="Incoming", event_key=uuid4().hex,
                        occurred_at=self.start + timedelta(minutes=minute))
        self.assertEqual(analytics.dashboard(counsellor=self.actor, **self.args)["operations"]["whatsapp_response"], 100)
        self.assertEqual(analytics.dashboard(**self.args)["trend"][0]["whatsapp"], 4)

    def test_followups_response_time_and_campaign_breakdowns(self):
        lead = self.lead("Application Submitted", owner="Administrator")
        handoff = audit("Lead assigned", lead=lead, before_value=self.actor, after_value="Administrator")
        frappe.db.set_value("UC Access Audit", handoff.name, "occurred_at", self.start + timedelta(minutes=20))
        campaign = self.native("UC Campaign", campaign_key=uuid4().hex, title="Review cohort", created_by=self.actor,
                               creation=self.start, state="Queued")
        for minute in (0, 1):
            self.native("UC Campaign Recipient", recipient_key=uuid4().hex, campaign=campaign, lead=lead,
                        creation=self.start + timedelta(minutes=minute), eligibility_state="Eligible")
        self.outbox(lead, "Delivered", minutes=2, campaign=campaign)
        outbound = self.outbox(lead, "Delivered", minutes=6)
        self.native("UC Dispatch Attempt", attempt_key=f"{outbound}:1", outbox=outbound, lead=lead,
                    started_at=self.start + timedelta(minutes=10), outcome="Accepted", attempt_number=1)
        self.outbox(lead, "Delivered", minutes=30)
        when_due = self.start + timedelta(hours=4)
        task = {"reference_type": "CRM Lead", "reference_name": lead, "uc_follow_up": 1, "uc_due_at": when_due}
        self.native("ToDo", **task, status="Closed", allocated_to="Administrator", uc_completed_by=self.actor,
                    uc_completed_at=when_due, uc_due_at_completion=when_due)
        self.native("ToDo", **task, status="Open", allocated_to=self.actor)
        report = analytics.dashboard(counsellor=self.actor, **self.args)
        self.assertEqual(report["admissions"]["total"], 0)
        self.assertEqual(report["operations"]["first_response"], 10)
        self.assertEqual(report["operations"]["followup_compliance"], 50)
        self.assertEqual(report["operations"]["overdue"], 1)
        self.assertEqual(report["operations"]["workload"], 0)
        self.assertEqual(report["campaigns"][0]["delivered"], 1)
        self.assertEqual(report["campaigns"][0]["eligible"], 1)
        self.assertEqual([row.lead for row in analytics.drilldown("campaign_eligible", value=campaign, **self.args)["items"]], [lead])
        self.assertEqual([row.lead for row in analytics.drilldown("campaign_delivered", value=campaign, **self.args)["items"]], [lead])
        self.assertEqual([row.lead for row in analytics.drilldown("ageing", value="7+ days", counsellor=self.actor, **self.args)["items"]], [lead])
        self.assertEqual(analytics.dashboard(**self.args)["admissions"]["submitted"], 1)

    def test_lead_user_permission_applies_to_aggregates_and_lists(self):
        allowed = self.lead("Interested")
        self.lead("Interested")
        manager = f"manager-{self.source}@example.test"
        person = frappe.get_doc({"doctype": "User", "email": manager, "first_name": "Dashboard manager",
                                 "send_welcome_email": 0}).insert(ignore_permissions=True)
        person.add_roles("Admissions Manager", "Sales Manager")
        frappe.get_doc({"doctype": "User Permission", "user": manager, "allow": "CRM Lead",
                        "for_value": allowed, "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
        frappe.set_user(manager)
        self.assertEqual(analytics.dashboard(**self.args)["admissions"]["total"], 1)
        self.assertEqual([row.lead for row in analytics.drilldown("total", **self.args)["items"]], [allowed])
        self.assertEqual(api.overview()["total"], 1)
        self.assertEqual(api.overview()["interested"], 1)
        self.assertEqual(api.bootstrap()["programmes"], [frappe.db.get_value("CRM Lead", allowed, "uc_programme")])
