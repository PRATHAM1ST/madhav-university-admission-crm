"""Provider contracts and network-free HTTP fixtures for the demo."""
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
from string import Formatter
from urllib.parse import urlsplit

from university_communications.exotel import Request, normalize_receipt, receipt_fixture

PHONE_ID = "100000000000001"
META_VERSION = "v23.0"
META_PATH = f"/{META_VERSION}/{PHONE_ID}/messages"
MEDIA_PATH = f"/{META_VERSION}/{PHONE_ID}/media"
TEMPLATE_PATH = f"/{META_VERSION}/100000000000002/message_templates"
EXOTEL_SID = "fictional-university"
ORIGINS = {
    "WhatsApp": "https://meta.admissions.invalid",
    "Voice": "https://voice.admissions.invalid",
    "SMS": "https://sms.admissions.invalid",
}
EXOTEL_PATHS = {"Voice": "/v1/Accounts/{account_sid}/Calls/connect", "SMS": "/v1/Accounts/{account_sid}/Sms/send"}
META_TOKEN = "fictional-meta-bearer"
META_APP_SECRET = b"fictional-admissions-meta-fixture"
EXOTEL_AUTH = "Basic ZmljdGlvbmFsLWtleTpmaWN0aW9uYWwtdG9rZW4="
EXOTEL_CALLBACK_TOKEN = "fictional-exotel-callback"
META_RECEIPT_STATES = {"sent": "Sent", "delivered": "Delivered", "read": "Read", "failed": "Failed"}


@dataclass(frozen=True)
class DispatchResult:
    state: str
    provider_object_id: str | None
    reason: str = ""


def meta_request(correlation, recipient, content, *, template=None, variables=None, reply_to=None,
                 reaction=None, media=None):
    fields = {
        "messaging_product": "whatsapp", "recipient_type": "individual", "to": recipient.lstrip("+"),
        "biz_opaque_callback_data": correlation,
    }
    if template:
        parameters = [
            {"type": "text", "text": (variables or {})[name]}
            for _, name, _, _ in Formatter().parse(template["body"]) if name is not None
        ]
        details = {
            "name": template["template_revision_key"].replace("-", "_"),
            "language": {"code": template.get("language") or "en"},
        }
        components = [{"type": "body", "parameters": parameters}] if parameters else []
        buttons = [line.strip() for line in (template.get("quick_reply_buttons") or "").splitlines() if line.strip()]
        for index, _ in enumerate(buttons):
            components.append({"type": "button", "sub_type": "quick_reply", "index": str(index),
                               "parameters": [{"type": "payload", "payload": f"{correlation}:{index}"}]})
        if components:
            details["components"] = components
        fields.update(type="template", template=details)
    elif reaction:
        fields.update(type="reaction", reaction={"message_id": reply_to, "emoji": reaction})
    else:
        if media:
            kind = media["kind"]
            details = {"id": media["id"]}
            if kind == "document":
                details["filename"] = media["filename"]
            if content and kind != "audio":
                details["caption"] = content
            fields.update({"type": kind, kind: details})
        else:
            fields.update(type="text", text={"body": content})
        if reply_to:
            fields["context"] = {"message_id": reply_to}
    return Request(META_PATH, "json", fields, correlation)


def meta_signature(body):
    return "sha256=" + hmac.new(META_APP_SECRET, body, hashlib.sha256).hexdigest()


def meta_envelope(**data):
    return {"object": "whatsapp_business_account", "entry": [{
        "id": "100000000000002", "changes": [{"field": "messages", "value": {
            "messaging_product": "whatsapp", "metadata": {"phone_number_id": PHONE_ID}, **data,
        }}],
    }]}


def meta_template_fixture(method, authorization, path, definition, decision="PENDING"):
    if authorization != f"Bearer {META_TOKEN}" or path != TEMPLATE_PATH or method not in ("POST", "GET"):
        raise ValueError("Invalid Meta template fixture request.")
    name = definition["name"]
    category = definition["category"]
    if not re.fullmatch(r"[a-z0-9_]{1,128}", name) or category not in ("UTILITY", "MARKETING"):
        raise ValueError("Invalid Meta template name or category.")
    identifier = str(int(hashlib.sha256(f"{name}:{definition['language']}".encode()).hexdigest()[:13], 16))
    row = {"id": identifier, "status": "PENDING" if method == "POST" else decision, "category": category}
    return row if method == "POST" else {"data": [{**row, **definition}]}


def read_meta_event(body, signature):
    if not isinstance(body, bytes) or len(body) > 64 * 1024:
        raise ValueError("Invalid Meta fixture body.")
    if not isinstance(signature, str) or not signature.isascii() or not hmac.compare_digest(meta_signature(body), signature):
        raise ValueError("Invalid Meta fixture signature.")
    try:
        event = json.loads(body)
        entry, = event["entry"]
        change, = entry["changes"]
        value = change["value"]
        if (event["object"] != "whatsapp_business_account" or entry["id"] != "100000000000002"
                or change["field"] != "messages" or value["messaging_product"] != "whatsapp"
                or value["metadata"]["phone_number_id"] != PHONE_ID):
            raise ValueError("Unexpected Meta fixture envelope.")
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Invalid Meta fixture envelope.") from exc
    return value


class DummyProvider:
    def __init__(self, channel, origin):
        self.channel = channel
        self.origin = origin
        self.path = META_PATH if channel == "WhatsApp" else EXOTEL_PATHS[channel].format(account_sid=EXOTEL_SID)
        self.authorization = f"Bearer {META_TOKEN}" if channel == "WhatsApp" else EXOTEL_AUTH

    def dispatch(self, request, scenario):
        url = self.origin + request.path.replace("{account_sid}", EXOTEL_SID)
        try:
            status, body = self.exchange("POST", url, self.authorization, request.encoding, request.fields, scenario)
        except TimeoutError:
            return DispatchResult("Unknown", None, "Submission timed out. Reconcile before sending again.")
        if status not in (200, 201):
            reason = "Simulated provider rate limit. No submission was accepted." if status == 429 else "Simulated provider rejection. No submission was accepted."
            return DispatchResult("Failed", None, reason)
        provider_id = (body["messages"][0]["id"] if self.channel == "WhatsApp"
                       else body["Call" if self.channel == "Voice" else "SMSMessage"]["Sid"])
        return DispatchResult("Accepted", provider_id)

    def exchange(self, method, url, authorization, encoding, fields, scenario):
        """A closed in-process router. It never opens a socket."""
        error = {"error": {"message": "Invalid request", "code": 100}} if self.channel == "WhatsApp" else {
            "RestException": {"Status": 400, "Message": "Invalid request"},
        }
        if not hmac.compare_digest(authorization, self.authorization):
            return 401, error
        if self.channel == "WhatsApp" and url == self.origin + MEDIA_PATH:
            if method != "POST":
                return 405, error
            if encoding != "multipart" or fields.get("messaging_product") != "whatsapp" or not fields.get("file") or not fields.get("type"):
                return 400, error
            digest = hashlib.sha256(fields["file"]).hexdigest()
            return 200, {"id": str(int(digest[:13], 16))}
        if url != self.origin + self.path:
            return 404, error
        if method != "POST":
            return 405, error
        if not self.valid_fields(encoding, fields):
            return 400, error
        if scenario == "Rejected":
            return 400, error
        if scenario == "Rate Limited":
            return 429, error
        if scenario == "Timeout":
            raise TimeoutError
        correlation = fields.get("biz_opaque_callback_data") or fields["CustomField"]
        sid = hashlib.sha256(f"{self.channel}:{correlation}".encode()).hexdigest()[:32]
        if self.channel == "WhatsApp":
            return 200, {"messaging_product": "whatsapp", "contacts": [{"input": fields["to"], "wa_id": fields["to"]}],
                         "messages": [{"id": "wamid." + sid}]}
        key = "Call" if self.channel == "Voice" else "SMSMessage"
        return 200, {key: {"Sid": sid, "Status": "queued", "From": fields["From"], "To": fields["To"]}}

    def valid_fields(self, encoding, fields):
        if self.channel == "WhatsApp":
            kind = fields.get("type")
            content = fields.get(kind, {})
            return (encoding == "json" and fields.get("messaging_product") == "whatsapp"
                    and bool(re.fullmatch(r"[1-9]\d{7,14}", fields.get("to", "")))
                    and bool(fields.get("biz_opaque_callback_data"))
                    and ((kind == "text" and bool(content.get("body")))
                         or (kind in ("image", "document", "video", "audio") and bool(content.get("id")))
                         or (kind == "reaction" and bool(content.get("message_id")) and bool(content.get("emoji")))
                         or (kind == "template" and bool(content.get("name"))
                             and bool(content.get("language", {}).get("code")))))
        required = ("From", "To", "CustomField", "StatusCallback")
        required += ("CallerId",) if self.channel == "Voice" else ("Body", "DltEntityId", "DltTemplateId")
        return encoding == "form" and all(fields.get(key) for key in required)

    def upload_media(self, data, mime):
        status, result = self.exchange("POST", self.origin + MEDIA_PATH, self.authorization, "multipart",
                                       {"messaging_product": "whatsapp", "file": data, "type": mime}, "Success")
        if status != 200:
            raise ValueError("Meta fixture rejected the upload.")
        return result["id"]

    def receipt(self, provider_id, correlation, state, *, recipient="", timestamp="0"):
        if self.channel == "WhatsApp":
            body = json.dumps(meta_envelope(statuses=[{
                "id": provider_id, "status": state.lower(), "timestamp": str(timestamp),
                "recipient_id": recipient.lstrip("+"), "biz_opaque_callback_data": correlation,
            }])).encode()
            return body, meta_signature(body)
        return receipt_fixture(self.channel, provider_id, correlation, state), EXOTEL_CALLBACK_TOKEN

    def verify_receipt(self, payload, token, provider_id, correlation, *, recipient=None):
        if not provider_id or not correlation:
            raise ValueError("Missing provider receipt correlation.")
        if self.channel == "WhatsApp":
            envelope = read_meta_event(payload, token)
            try:
                status, = envelope["statuses"]
                state = META_RECEIPT_STATES[status["status"]]
                matches = (status["id"] == provider_id and status["biz_opaque_callback_data"] == correlation
                           and (recipient is None or status["recipient_id"] == recipient.lstrip("+")))
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("Invalid Meta receipt fields.") from exc
            if not matches:
                raise ValueError("Meta receipt does not match the intent.")
            return state
        if not isinstance(token, str) or not token.isascii() or not hmac.compare_digest(token, EXOTEL_CALLBACK_TOKEN):
            raise ValueError("Invalid Exotel callback token.")
        key = "CallSid" if self.channel == "Voice" else "SmsSid"
        if not isinstance(payload, dict) or payload.get(key) != provider_id or payload.get("CustomField") != correlation:
            raise ValueError("Exotel receipt does not match the intent.")
        try:
            return normalize_receipt(self.channel, payload)
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValueError("Invalid Exotel receipt status.") from exc


def get_provider(account, endpoints=None):
    if account.provider != "Dummy":
        raise ValueError("Only the network-free providers are supported.")
    origin = (endpoints or {}).get(account.channel, ORIGINS[account.channel])
    parts = urlsplit(origin)
    if (parts.scheme != "https" or not parts.hostname or not parts.hostname.endswith(".invalid")
            or origin != f"https://{parts.hostname}"):
        raise ValueError("Provider endpoints must use a reserved HTTPS .invalid origin.")
    return DummyProvider(account.channel, origin)
