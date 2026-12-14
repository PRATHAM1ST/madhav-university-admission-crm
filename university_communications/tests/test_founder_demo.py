"""Safety and scope of the founder rehearsal restore."""
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from university_communications.api import create_lead
from university_communications.founder_demo import FOUNDER_INTAKE, reset_demo


class TestFounderDemo(FrappeTestCase):
    def test_restore_requires_the_demo_site_confirmation_and_tagged_fixture(self):
        frappe.set_user("Administrator")
        other = create_lead("QA unrelated", "MBA", "+910000001002")["name"]
        founder = create_lead("QA founder", "MBA", "+910000001001", source_key=FOUNDER_INTAKE)["name"]
        with self.assertRaises(frappe.PermissionError):
            reset_demo("restore-founder-intake")
        with patch("university_communications.founder_demo.check_demo_site"):
            with self.assertRaises(frappe.ValidationError):
                reset_demo()
            with self.assertRaises(frappe.ValidationError):
                reset_demo("restore-founder-intake")
            frappe.db.set_value("CRM Lead", founder, {"uc_is_demo": 1, "uc_stage": "Interested"})
            initial_owner = frappe.db.get_value("CRM Lead", other, "lead_owner")
            self.assertEqual(reset_demo("restore-founder-intake")["name"], founder)
            self.assertEqual(reset_demo("restore-founder-intake")["stage"], "New")
            result = frappe.db.get_value("CRM Lead", founder, ["uc_stage", "lead_owner"], as_dict=True)
            self.assertEqual(result.uc_stage, "New")
            self.assertFalse(result.lead_owner)
            self.assertEqual(frappe.db.get_value("CRM Lead", other, "lead_owner"), initial_owner)
