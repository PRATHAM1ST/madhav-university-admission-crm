from dataclasses import replace
import json
from types import SimpleNamespace
import unittest

from university_communications.exotel import request_for
from university_communications.providers import get_provider, meta_envelope, meta_request, meta_signature


class MockTransportTests(unittest.TestCase):
    def provider(self, channel, endpoints=None):
        return get_provider(SimpleNamespace(provider="Dummy", channel=channel), endpoints)

    def test_meta_uses_cloud_api_and_distinct_callback_states(self):
        request = meta_request("intent", "+919000000001", "Reply", reply_to="wamid.original")
        self.assertEqual(request.path, "/v23.0/100000000000001/messages")
        self.assertEqual(request.fields["context"], {"message_id": "wamid.original"})
        provider = self.provider("WhatsApp")
        result = provider.dispatch(request, "Success")
        self.assertEqual(result.state, "Accepted")
        payload, signature = provider.receipt(result.provider_object_id, "intent", "Delivered")
        self.assertEqual(provider.verify_receipt(payload, signature, result.provider_object_id, "intent"), "Delivered")
        with self.assertRaises(ValueError):
            provider.verify_receipt(payload + b" ", signature, result.provider_object_id, "intent")

    def test_exotel_contract_rejects_bad_form_and_wrong_callback_identity(self):
        request = request_for("Voice", "intent", "+919000000001", "")
        provider = self.provider("Voice")
        self.assertEqual(provider.dispatch(replace(request, fields={}), "Success").state, "Failed")
        self.assertEqual(provider.dispatch(request, "Rate Limited").state, "Failed")
        self.assertEqual(provider.dispatch(request, "Timeout").state, "Unknown")
        result = provider.dispatch(request, "Success")
        payload, token = provider.receipt(result.provider_object_id, "intent", "In Progress")
        with self.assertRaises(ValueError):
            provider.verify_receipt(payload, token, "other-call", "intent")
        self.assertEqual(provider.verify_receipt(payload, token, result.provider_object_id, "intent"), "In Progress")

    def test_status_fixtures_check_sender_shape_and_required_ids(self):
        provider = self.provider("WhatsApp")
        body, signature = provider.receipt("wamid.demo", "intent", "Read", recipient="+919000000001")
        self.assertEqual(provider.verify_receipt(body, signature, "wamid.demo", "intent", recipient="+919000000001"), "Read")
        with self.assertRaises(ValueError):
            provider.verify_receipt(body, signature, "wamid.demo", "intent", recipient="+919000000002")
        with self.assertRaises(ValueError):
            provider.verify_receipt(body, signature, None, "intent")
        with self.assertRaises(ValueError):
            provider.verify_receipt(body, "é", "wamid.demo", "intent")
        malformed = json.dumps(meta_envelope(statuses=[{"id": "wamid.demo"}])).encode()
        with self.assertRaises(ValueError):
            provider.verify_receipt(malformed, meta_signature(malformed), "wamid.demo", "intent")

    def test_only_reserved_mock_origins_are_accepted(self):
        with self.assertRaises(ValueError):
            self.provider("Voice", {"Voice": "https://api.exotel.com"})
        with self.assertRaises(ValueError):
            self.provider("WhatsApp", {"WhatsApp": "https://graph.facebook.com"})
        self.provider("SMS", {"SMS": "https://sms-local.invalid"})

    def test_meta_media_upload_and_reaction_use_a_single_provider(self):
        provider = self.provider("WhatsApp")
        media = {"id": provider.upload_media(b"fixture image", "image/png"), "kind": "image", "filename": "fixture.png"}
        message = meta_request("image", "+919000000001", "Sample", media=media)
        self.assertEqual(message.fields["image"], {"id": media["id"], "caption": "Sample"})
        self.assertEqual(provider.dispatch(message, "Success").state, "Accepted")
        reaction = meta_request("react", "+919000000001", "", reaction="👍", reply_to="wamid.original")
        self.assertEqual(reaction.fields["reaction"], {"emoji": "👍", "message_id": "wamid.original"})
        self.assertEqual(provider.dispatch(reaction, "Success").state, "Accepted")
