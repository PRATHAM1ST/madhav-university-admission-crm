"""Exotel request and callback formats used by the network-free simulator."""
from dataclasses import dataclass
from string import Formatter


@dataclass(frozen=True)
class Request:
    path: str
    encoding: str
    fields: dict
    correlation: str


def request_for(channel, correlation, recipient, content, *, template=None, variables=None,
                sender="+910000000000", agent="+910000000001"):
    variables = variables or {}
    # A reserved fixture hostname makes clear that this is a callback shape only.
    callback = f"https://admissions.invalid/exotel/{channel.lower()}"
    if channel == "Voice":
        return Request("/v1/Accounts/{account_sid}/Calls/connect", "form", {
            "From": agent, "To": recipient, "CallerId": sender, "Record": "true",
            "CustomField": correlation, "StatusCallback": callback,
            "StatusCallbackEvents": ["answered", "terminal"],
            "StatusCallbackContentType": "application/json",
        }, correlation)
    if channel == "SMS":
        return Request("/v1/Accounts/{account_sid}/Sms/send", "form", {
            "From": template["dlt_header"], "To": recipient, "Body": content,
            "DltEntityId": template["dlt_pe_id"], "DltTemplateId": template["dlt_content_id"],
            "StatusCallback": callback, "CustomField": correlation,
        }, correlation)

    message = {"type": "text", "text": {"body": content}}
    if template:
        parameters = [
            {"type": "text", "text": variables[name]}
            for _, name, _, _ in Formatter().parse(template["body"]) if name is not None
        ]
        details = {
            "name": template["template_revision_key"].replace("-", "_"),
            "language": {"policy": "deterministic", "code": template.get("language") or "en"},
        }
        if parameters:
            details["components"] = [{"type": "body", "parameters": parameters}]
        message = {"type": "template", "template": details}
    return Request("/v2/accounts/{account_sid}/messages", "json", {
        "custom_data": correlation, "status_callback": callback,
        "whatsapp": {"messages": [{
            "from": sender.lstrip("+"), "to": recipient.lstrip("+"), "content": message,
        }]},
    }, correlation)


VOICE_STATUS = {
    "queued": "Accepted", "ringing": "Ringing", "in-progress": "In Progress",
    "completed": "Completed", "busy": "Busy", "no-answer": "No Answer", "failed": "Failed",
}
WHATSAPP_STATUS = {
    "EX_MESSAGE_SENT": "Sent", "EX_MESSAGE_DELIVERED": "Delivered",
    "EX_MESSAGE_READ": "Read", "EX_MESSAGE_FAILED": "Failed",
    "30001": "Sent", "30002": "Delivered", "30003": "Read",
}


def normalize_receipt(channel, payload):
    if channel == "Voice":
        status = VOICE_STATUS.get(payload.get("Status"))
    elif channel == "SMS":
        raw = payload.get("Status", "")
        if str(payload.get("DetailedStatusCode")) == "20005":
            return "Delivered"
        if raw.startswith("failed"):
            return "Failed"
        status = {"queued": "Accepted", "sending": "Accepted", "submitted": "Sent", "sent": "Sent"}.get(raw)
    else:
        message, = payload["whatsapp"]["messages"]
        code = str(message.get("exo_status_code", ""))
        if code.isdigit() and 30004 <= int(code) <= 30041:
            return "Failed"
        status = WHATSAPP_STATUS.get(message.get("exo_detailed_status")) or WHATSAPP_STATUS.get(code)
    if not status:
        raise ValueError(f"Unrecognized Exotel {channel} status.")
    return status


def receipt_fixture(channel, provider_id, correlation, status):
    if channel == "Voice":
        raw = next(raw for raw, normalized in VOICE_STATUS.items() if normalized == status)
        return {
            "CallSid": provider_id, "CustomField": correlation, "Status": raw,
            "EventType": "answered" if status == "In Progress" else "terminal",
        }
    if channel == "SMS":
        raw, code = {"Delivered": ("sent", "20005"), "Failed": ("failed", "24990")}[status]
        return {"SmsSid": provider_id, "CustomField": correlation, "Status": raw, "DetailedStatusCode": code}
    code = {"Delivered": 30002, "Failed": 30004}[status]
    return {"whatsapp": {"messages": [{
        "sid": provider_id, "callback_type": "dlr", "exo_status_code": code, "custom_data": correlation,
    }]}}
