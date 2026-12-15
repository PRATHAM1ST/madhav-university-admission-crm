"""Programme references, personal notes, and controlled WhatsApp sharing."""
from urllib.parse import urlsplit

import frappe
from frappe.utils import cint

from university_communications.api import checked_text, queue_intent
from university_communications.domain import fingerprint
from university_communications.permissions import require_lead, require_manager, require_staff
from university_communications.policy import audit, eligibility, endpoint_for

KINDS = ("Programme details", "Eligibility", "Fees", "Scholarships", "Admissions guide",
         "FAQ", "Brochure", "Important dates", "Quick reply", "Shared note", "Link")
STATES = ("Draft", "Published", "Archived")
PROGRAMME_FIELDS = ["name", "title", "degree", "subject", "overview", "active"]
PAGE_SIZE = 24


def programme_key(value):
    return "".join(char for char in (value or "").casefold() if char.isalnum())


def match_programme(lead, programmes):
    key = programme_key(lead.uc_programme)
    active = [row for row in programmes if row.active]
    linked = next((row for row in active if row.name == lead.uc_reference_programme), None)
    if linked or not key:
        return linked
    matches = [row for row in active if key in {
        programme_key(row.title), programme_key(f"{row.degree} {row.subject}"),
    }]
    return matches[0] if len(matches) == 1 else None


def public_text(resource):
    return "\n\n".join(part for part in (resource.share_text, resource.url) if part)


def share_version(resource):
    return fingerprint({"resource": resource.name, "programme": resource.programme or None,
                        "content": public_text(resource)})


def whatsapp_context(lead):
    endpoint = endpoint_for(lead, "WhatsApp")
    if not endpoint:
        return {"blocked": "This enquiry needs a verified WhatsApp recipient.", "templates": []}
    actor = frappe.session.user
    blocked = eligibility(endpoint, actor=actor, operation="Reply")
    templates = []
    if blocked and not eligibility(endpoint, actor=actor, operation="Call"):
        account = frappe.db.get_value("UC Endpoint", endpoint, "provider_account")
        templates = frappe.get_all("UC Template", filters={
            "provider_account": account, "channel": "WhatsApp", "approval_status": "Approved",
        }, fields=["name", "title"], order_by="title asc")
    return {"blocked": blocked, "templates": templates}


@frappe.whitelist()
def library(lead=None, programme=None, search="", kind="", offset=0, manage=0):
    """Browse programmes and counsellor resources.

    :param kind: Filter by a resource type, such as Admissions guide, Brochure, or FAQ.
    :example kind: "Admissions guide"
    :sample: {"kind": "Admissions guide"}
    """
    require_staff()
    manage = cint(manage) == 1
    if manage:
        require_manager()
    enquiry = require_lead(lead) if lead else None
    programmes = frappe.get_all("UC Programme", filters={} if manage else {"active": 1},
                               fields=PROGRAMME_FIELDS, order_by="degree asc, subject asc, title asc")
    interest = match_programme(enquiry, programmes) if enquiry else None
    ids = {row.name for row in programmes}
    selected = (programme if programme in ids else "") if programme is not None else (interest.name if interest else "")
    search = checked_text(search, "Search", 120, required=False)
    items = frappe.db.sql("""
        select r.name, r.title, r.programme, r.kind, r.body, r.url, r.state, r.shareable, r.share_text
        from `tabUC Reference Resource` r left join `tabUC Programme` p on p.name=r.programme
        where (%(manage)s=1 or (r.state='Published' and
            (coalesce(r.programme, '')='' or p.active=1)))
          and (%(programme)s='' or coalesce(r.programme, '')='' or r.programme=%(programme)s)
          and (%(kind)s='' or r.kind=%(kind)s)
          and (%(query)s='' or r.title like %(pattern)s or r.kind like %(pattern)s or r.body like %(pattern)s
            or r.share_text like %(pattern)s or p.title like %(pattern)s
            or p.degree like %(pattern)s or p.subject like %(pattern)s)
        order by (coalesce(r.programme, '')='') asc, r.title asc, r.name asc
        limit %(limit)s offset %(offset)s
    """, {"manage": int(manage), "programme": selected, "kind": kind if kind in KINDS else "",
          "query": search, "pattern": f"%{search}%", "limit": PAGE_SIZE + 1,
          "offset": max(0, cint(offset))}, as_dict=True)
    for item in items:
        if item.state == "Published" and item.shareable:
            item["share_preview"] = public_text(item)
            item["share_version"] = share_version(item)
        if not manage and not item.shareable:
            item.pop("share_text", None)
    return {
        "items": items[:PAGE_SIZE], "has_more": len(items) > PAGE_SIZE,
        "programmes": programmes, "selected_programme": selected, "kinds": KINDS,
        "interest": interest, "lead_programme": enquiry.uc_programme if enquiry else None,
        "whatsapp": whatsapp_context(lead) if enquiry else None,
    }


def checked_programme(name):
    name = checked_text(name, "Programme", 140, required=False)
    if name and not frappe.db.exists("UC Programme", name):
        frappe.throw("Choose a catalogue programme.")
    return name or None


def checked_url(value):
    url = checked_text(value, "Resource link", 1000, required=False)
    if not url:
        return None
    try:
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                or parts.password is not None or any(char.isspace() or ord(char) < 32 or char == "\\" for char in url)):
            raise ValueError()
        _ = parts.port
    except ValueError:
        frappe.throw("Enter a valid HTTPS link without a username or password.")
    return url


@frappe.whitelist(methods=["POST"])
def save_programme(title, degree, subject, overview="", active=1, name=None):
    """Create or update a programme in the catalogue.

    :param name: Programme catalogue record ID when updating an existing programme.
    :example name: "UC-PROGRAMME-DEMO-0001"
    :sample: {"title": "B.Tech Computer Science"}
    """
    require_manager()
    values = {
        "title": checked_text(title, "Display name", 120), "degree": checked_text(degree, "Degree", 100),
        "subject": checked_text(subject, "Subject", 120),
        "overview": checked_text(overview, "Overview", 4000, required=False), "active": int(bool(cint(active))),
    }
    doc = frappe.get_doc("UC Programme", name, for_update=True) if name else frappe.new_doc("UC Programme")
    doc.update(values)
    doc.save(ignore_permissions=True)
    audit("Programme catalogue updated", target=doc.name)
    return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def set_interest(lead, programme):
    doc = require_lead(lead, write=True, for_update=True)
    record = frappe.get_doc("UC Programme", programme)
    if not record.active:
        frappe.throw("Choose an active programme.")
    doc.uc_reference_programme = record.name
    doc.uc_programme = record.title
    doc.save()
    audit("Catalogue interest set", lead=lead, target=record.name)
    return {"name": record.name, "title": record.title}


@frappe.whitelist(methods=["POST"])
def save_resource(title, kind, body="", *, programme=None, state="Draft", shareable=0, share_text="", url=None, name=None):
    """Create or update a counsellor reference resource.

    :param name: Reference resource ID when updating an existing resource.
    :example name: "UC-RESOURCE-DEMO-0001"
    :param kind: Resource type, such as Admissions guide, Brochure, or FAQ.
    :example kind: "Admissions guide"
    :choices state: ["Draft", "Published", "Archived"]
    :sample: {"kind": "Admissions guide", "body": "Bring a copy of your application."}
    """
    require_manager()
    if kind not in KINDS or state not in STATES:
        frappe.throw("Choose a valid resource type and publication state.")
    body = checked_text(body, "Counsellor reference", 8000, required=False)
    share_text = checked_text(share_text, "WhatsApp text", 2000, required=False)
    url = checked_url(url)
    shareable = int(bool(cint(shareable)))
    if not (body or url or share_text):
        frappe.throw("Enter reference text or a resource link.")
    if shareable and not (url or share_text):
        frappe.throw("Add WhatsApp text or a public link to share this resource.")
    if shareable and len("\n\n".join(part for part in (share_text, url) if part)) > 2000:
        frappe.throw("Keep the WhatsApp text and link within 2,000 characters combined.")
    values = {"title": checked_text(title, "Title", 140), "kind": kind, "body": body,
              "programme": checked_programme(programme), "state": state, "shareable": shareable,
              "share_text": share_text, "url": url}
    doc = frappe.get_doc("UC Reference Resource", name, for_update=True) if name else frappe.new_doc("UC Reference Resource")
    doc.update(values)
    doc.save(ignore_permissions=True)
    audit("Reference resource saved", target=doc.name, reason=state)
    return {"name": doc.name}


@frappe.whitelist()
def notes(programme="", search="", offset=0, archived=0):
    require_staff()
    search = checked_text(search, "Search", 120, required=False)
    rows = frappe.db.sql("""
        select n.name, n.title, n.programme, n.body, n.archived, p.title as programme_title
        from `tabUC Personal Reference Note` n left join `tabUC Programme` p on p.name=n.programme
        where n.owner=%(user)s and n.archived=%(archived)s
          and (%(programme)s='' or coalesce(n.programme, '')='' or n.programme=%(programme)s)
          and (%(query)s='' or n.title like %(pattern)s or n.body like %(pattern)s)
        order by n.modified desc, n.name asc limit %(limit)s offset %(offset)s
    """, {"user": frappe.session.user, "archived": int(bool(cint(archived))), "programme": programme,
          "query": search, "pattern": f"%{search}%", "limit": PAGE_SIZE + 1, "offset": max(0, cint(offset))}, as_dict=True)
    return {"items": rows[:PAGE_SIZE], "has_more": len(rows) > PAGE_SIZE}


@frappe.whitelist(methods=["POST"])
def save_note(title, body, programme=None, archived=0, name=None):
    """Save a personal reference note for the signed-in user.

    :param name: Personal note record ID when editing an existing note.
    :example name: "UC-NOTE-DEMO-0001"
    """
    require_staff()
    doc = frappe.get_doc("UC Personal Reference Note", name, for_update=True) if name else frappe.new_doc("UC Personal Reference Note")
    if name and doc.owner != frappe.session.user:
        frappe.throw("This note belongs to another user.", frappe.PermissionError)
    doc.update({"title": checked_text(title, "Note title", 120), "body": checked_text(body, "Note", 4000),
                "programme": checked_programme(programme), "archived": int(bool(cint(archived)))})
    doc.save(ignore_permissions=True)
    return {"name": doc.name}


def shareable_resource(name, *, for_update=False):
    if not frappe.db.exists("UC Reference Resource", name):
        return None
    resource = frappe.get_doc("UC Reference Resource", name, for_update=for_update)
    if resource.state != "Published" or not resource.shareable or not public_text(resource):
        return None
    if resource.programme and not frappe.db.get_value("UC Programme", resource.programme, "active", for_update=for_update):
        return None
    return resource


@frappe.whitelist(methods=["POST"])
def share(lead, resource, version, idempotency_key):
    require_lead(lead, write=True)
    doc = shareable_resource(resource)
    if not doc or share_version(doc) != version:
        frappe.throw("The shareable resource changed. Refresh the reference and try again.")
    return queue_intent(lead, "WhatsApp", idempotency_key, content=public_text(doc), operation="Reply",
                        reference_resource=doc.name, reference_version=version)
