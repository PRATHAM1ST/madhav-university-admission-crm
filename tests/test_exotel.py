import unittest


class ExotelContractTests(unittest.TestCase):
    def test_voice_callback_distinguishes_answered_from_terminal(self):
        from university_communications.exotel import normalize_receipt

        self.assertEqual(normalize_receipt("Voice", {
            "CallSid": "call-1", "EventType": "answered", "Status": "in-progress",
        }), "In Progress")
        self.assertEqual(normalize_receipt("Voice", {
            "CallSid": "call-1", "EventType": "terminal", "Status": "no-answer",
        }), "No Answer")

    def test_sms_request_carries_registered_header_and_template(self):
        from university_communications.exotel import request_for

        request = request_for(
            "SMS", "intent-1", "+919000000001", "Demo response",
            template={"dlt_header": "DEMO", "dlt_pe_id": "pe-1", "dlt_content_id": "template-1"},
        )
        self.assertEqual(request.path, "/v1/Accounts/{account_sid}/Sms/send")
        self.assertEqual(request.fields["From"], "DEMO")
        self.assertEqual(request.fields["DltEntityId"], "pe-1")
        self.assertEqual(request.fields["DltTemplateId"], "template-1")
        self.assertEqual(request.fields["CustomField"], "intent-1")

    def test_whatsapp_parameters_follow_template_order(self):
        from university_communications.exotel import request_for

        request = request_for(
            "WhatsApp", "intent-1", "+919000000001", "",
            template={"template_revision_key": "demo-v1", "body": "{programme} for {first_name}"},
            variables={"first_name": "Aanya", "programme": "B.Tech"},
        )
        message = request.fields["whatsapp"]["messages"][0]
        self.assertEqual(message["to"], "919000000001")
        self.assertEqual(message["content"]["template"]["components"][0]["parameters"], [
            {"type": "text", "text": "B.Tech"}, {"type": "text", "text": "Aanya"},
        ])
