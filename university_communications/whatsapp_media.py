"""Private Frappe attachments for simulated WhatsApp replies."""
import base64
import binascii
import hashlib
from pathlib import PurePath

import frappe
from frappe.utils.file_manager import save_file

from university_communications.api import checked_text, parse
from university_communications.permissions import require_lead
from university_communications.policy import eligibility, endpoint_for

MAX_BYTES = 3 * 1024 * 1024
TYPES = {
    ".jpg": ("image", "image/jpeg"), ".jpeg": ("image", "image/jpeg"), ".png": ("image", "image/png"),
    ".pdf": ("document", "application/pdf"), ".mp4": ("video", "video/mp4"),
    ".m4a": ("audio", "audio/mp4"), ".mp3": ("audio", "audio/mpeg"),
}


def file_details(filename, data):
    ext = PurePath(filename).suffix.lower()
    signatures = {
        ".jpg": data.startswith(b"\xff\xd8\xff"), ".jpeg": data.startswith(b"\xff\xd8\xff"),
        ".png": data.startswith(b"\x89PNG\r\n\x1a\n"), ".pdf": data.startswith(b"%PDF-"),
        ".mp4": data[4:8] == b"ftyp", ".m4a": data[4:8] == b"ftyp",
        ".mp3": data.startswith(b"ID3") or (len(data) > 2 and data[0] == 0xff and data[1] & 0xe0 == 0xe0),
    }
    if not signatures.get(ext) or len(data) > MAX_BYTES:
        frappe.throw("Choose a JPEG, PNG, PDF, MP4, M4A or MP3 file of up to 3 MB.")
    kind, mime = TYPES[ext]
    return {"filename": filename, "kind": kind, "mime": mime, "sha256": hashlib.sha256(data).hexdigest()}


def read_attachment(lead, name):
    doc = frappe.get_doc("File", name)
    if not doc.is_private or doc.is_remote_file or doc.attached_to_doctype != "CRM Lead" or doc.attached_to_name != lead:
        frappe.throw("Choose an attachment from this applicant.", frappe.PermissionError)
    data = doc.get_content()
    return file_details(doc.file_name, data), data


@frappe.whitelist(methods=["POST"])
def attach(lead, filename, content):
    """Upload a private document or supported image for an eligible WhatsApp reply.

    :param content: Base64-encoded file bytes without a data URL prefix. Decoded files must be at most 3 MB.
    :example content: "JVBERi0xLjcK"
    """
    require_lead(lead, write=True)
    endpoint = endpoint_for(lead, "WhatsApp")
    error = eligibility(endpoint, actor=frappe.session.user, operation="Reply") if endpoint else "Verify the WhatsApp recipient first."
    if error:
        frappe.throw(error)
    filename = checked_text(filename, "Filename", 140)
    if "/" in filename or "\\" in filename:
        frappe.throw("Enter a filename without a path.")
    if not isinstance(content, str) or len(content) > (MAX_BYTES * 4 // 3 + 4):
        frappe.throw("Choose an attachment of up to 3 MB.")
    try:
        data = base64.b64decode(content, validate=True)
    except (ValueError, binascii.Error):
        frappe.throw("The attachment payload is invalid.")
    details = file_details(filename, data)
    doc = save_file(filename, data, "CRM Lead", lead, is_private=1)
    return {"file": doc.name, **details}


@frappe.whitelist(methods=["GET"])
def download(intent):
    message = frappe.get_doc("UC Outbox", intent)
    require_lead(message.lead)
    metadata = parse(message.variables_json) or {}
    attachment = metadata.get("attachment") if message.channel == "WhatsApp" else None
    if not attachment:
        frappe.throw("This message has no attachment.")
    details, data = read_attachment(message.lead, attachment["file"])
    if details != {key: value for key, value in attachment.items() if key != "file"}:
        frappe.throw("This attachment changed after the message was queued.")
    frappe.local.response.update({"type": "download", "filename": details["filename"], "filecontent": data,
                                  "content_type": details["mime"],
                                  "display_content_as": "attachment" if details["kind"] == "document" else "inline"})
