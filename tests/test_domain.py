import unittest
from university_communications.domain import normalize_phone, render_template, sms_segments, project_status, fingerprint


class DomainTests(unittest.TestCase):
    def test_distribution_brings_lighter_workloads_up_first(self):
        from university_communications.domain import balance_leads

        self.assertEqual(
            balance_leads(["one", "two", "three", "four"], {"neha": 3, "riya": 0}),
            {"one": "riya", "two": "riya", "three": "riya", "four": "neha"},
        )

    def test_voice_terminal_receipt_ignores_late_ringing(self):
        self.assertEqual(project_status("In Progress", "No Answer", "Voice"), "No Answer")
        self.assertEqual(project_status("No Answer", "Ringing", "Voice"), "No Answer")
        self.assertEqual(project_status("Completed", "Busy", "Voice"), "Completed")

    def test_normalize_phone(self):
        self.assertEqual(normalize_phone("98765 43210"), "+919876543210")
        self.assertEqual(normalize_phone("+44 7700 900123"), "+447700900123")
        for value in ["", "123", "+00 12345678", "hello"]:
            with self.assertRaises(ValueError):
                normalize_phone(value)

    def test_template_rejects_missing_and_extra_variables(self):
        self.assertEqual(render_template("Hello {first_name}", {"first_name": "Aanya"}), "Hello Aanya")
        for values in [{}, {"first_name": "A", "secret": "x"}]:
            with self.assertRaises(ValueError):
                render_template("Hello {first_name}", values)

    def test_sms_counts_extension_and_utf16(self):
        self.assertEqual(sms_segments("a" * 160), {"encoding": "GSM-7", "units": 160, "segments": 1})
        self.assertEqual(sms_segments("^" * 81)["segments"], 2)
        self.assertEqual(sms_segments("अ" * 71)["segments"], 2)
        self.assertEqual(sms_segments("😀" * 36)["segments"], 2)

    def test_late_events_do_not_regress(self):
        self.assertEqual(project_status("Read", "Sent", "WhatsApp"), "Read")
        self.assertEqual(project_status("Failed", "Delivered", "WhatsApp"), "Delivered")
        self.assertEqual(project_status("Delivered", "Failed", "WhatsApp"), "Delivered")
        self.assertEqual(project_status("Failed", "Sent", "WhatsApp"), "Failed")
        with self.assertRaises(ValueError):
            project_status("Delivered", "Read", "SMS")

    def test_hash_is_key_order_independent(self):
        self.assertEqual(fingerprint({"a": 1, "b": 2}), fingerprint({"b": 2, "a": 1}))


if __name__ == "__main__":
    unittest.main()
