"""Lead-scoped views across outbound intents and inbound Meta messages."""
import json
from string import Formatter

import frappe
from frappe.defaults import get_user_default, set_user_default
from frappe.utils import cint, get_datetime

from university_communications.api import checked_text
from university_communications.demo import require_simulation
from university_communications.permissions import require_lead, require_manager, require_staff, visible_lead_select
from university_communications.policy import audit
from university_communications.providers import META_TOKEN, TEMPLATE_PATH, get_provider, meta_template_fixture

PAGE_SIZE = 35
TEMPLATE_FIELDS = ["name", "title", "template_revision_key", "category", "header_text", "body", "footer_text",
                   "quick_reply_buttons", "language", "approval_status", "provider_status"]


@frappe.whitelist(methods=["GET"])
def inbox(query="", offset=0):
    """List permitted message conversations in the admissions inbox.

    :param query: Filter conversations by applicant name or programme.
    :example query: "Asha"
    :sample: {"query": "Asha"}
    """
    require_staff()
    query = checked_text(query, "Applicant search", 120, required=False)
    visible = visible_lead_select(["name", "lead_name", "uc_programme"])
    rows = frappe.db.sql(f"""
        with visible as ({visible}),
        scoped as (
            select * from visible where lead_name like %(query)s or uc_programme like %(query)s
        ),
        messages as (
            select o.name, o.lead, o.channel, o.creation, left(o.content, 160) as preview,
                   o.state, 0 as incoming
              from `tabUC Outbox` o join scoped l on l.name=o.lead
             where o.channel in ('WhatsApp', 'SMS')
            union all
            select e.name, e.lead, e.channel, e.creation, left(e.content, 160), null, 1
              from `tabUC Provider Event` e join scoped l on l.name=e.lead
             where e.channel='WhatsApp' and e.event_type='Incoming' and e.processing_state='Processed'
        ),
        threads as (
            select *, row_number() over (partition by lead, channel order by creation desc, incoming desc, name desc) as row_rank,
                   max(case when incoming=1 then creation end) over (partition by lead, channel) as last_incoming
              from messages
        )
        select t.lead, t.channel, t.creation, t.preview, t.state, t.incoming, t.last_incoming,
               l.lead_name, l.uc_programme
          from threads t join scoped l on l.name=t.lead where t.row_rank=1
         order by t.creation desc, t.lead, t.channel limit %(size)s offset %(offset)s
    """, {"query": f"%{query}%", "size": PAGE_SIZE + 1, "offset": max(0, min(cint(offset), 10000))}, as_dict=True)
    for row in rows[:PAGE_SIZE]:
        latest = row.pop("last_incoming")
        last_read = get_user_default(f"uc_whatsapp_read:{row.lead}") if latest else None
        row.unread = bool(latest and (not last_read or latest > get_datetime(last_read)))
    return {"items": rows[:PAGE_SIZE], "has_more": len(rows) > PAGE_SIZE}


@frappe.whitelist()
def templates_for_review():
    require_manager()
    return frappe.get_list("UC Template", filters={"channel": "WhatsApp"}, fields=TEMPLATE_FIELDS,
                           order_by="title asc, name asc", limit_page_length=200)


def template_definition(doc):
    names = [name for _, name, _, _ in Formatter().parse(doc.body) if name is not None]
    examples = {"first_name": "Sample Applicant", "programme": "Sample Programme"}
    if set(names) - set(examples):
        frappe.throw("Choose template variables for first name and programme.")
    numbered = iter(range(1, len(names) + 1))
    body = "".join(text + (f"{{{{{next(numbered)}}}}}" if name is not None else "")
                   for text, name, _, _ in Formatter().parse(doc.body))
    if len(body) > 1024:
        frappe.throw("WhatsApp template bodies can contain up to 1,024 characters.")
    component = {"type": "BODY", "text": body}
    if names:
        component["example"] = {"body_text": [[examples[name] for name in names]]}
    components = [component]
    if doc.header_text:
        components.insert(0, {"type": "HEADER", "format": "TEXT", "text": checked_text(doc.header_text, "Header", 60)})
    if doc.footer_text:
        components.append({"type": "FOOTER", "text": checked_text(doc.footer_text, "Footer", 60)})
    buttons = [line.strip() for line in (doc.quick_reply_buttons or "").splitlines() if line.strip()]
    if len(buttons) > 3 or any(len(line) > 25 for line in buttons):
        frappe.throw("Use up to three quick reply buttons of at most 25 characters each.")
    if buttons:
        components.append({"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": line} for line in buttons]})
    return {"name": doc.template_revision_key.replace("-", "_"), "category": doc.category or "UTILITY",
            "language": doc.language or "en", "components": components}


@frappe.whitelist(methods=["POST"])
def review_template(name, decision="Submit"):
    require_manager()
    require_simulation()
    if decision not in ("Submit", "Approved", "Rejected"):
        frappe.throw("Choose a simulated review result.")
    doc = frappe.get_doc("UC Template", name, for_update=True)
    doc.check_permission("write")
    if doc.channel != "WhatsApp":
        frappe.throw("Choose a WhatsApp template.")
    account = frappe.get_doc("UC Provider Account", doc.provider_account)
    get_provider(account, frappe.conf.get("uc_mock_endpoints"))
    if account.channel != doc.channel:
        frappe.throw("The selected account belongs to a different channel.")
    definition = template_definition(doc)
    authorization = f"Bearer {META_TOKEN}"
    if decision == "Submit":
        response = meta_template_fixture("POST", authorization, TEMPLATE_PATH, definition)
    else:
        if doc.provider_status != "PENDING":
            frappe.throw("Submit this revision for review first.")
        response = meta_template_fixture("GET", authorization, TEMPLATE_PATH, definition, decision.upper())["data"][0]
        if response["id"] != doc.provider_template_id:
            frappe.throw("The simulated provider returned a different template revision.")
    status = response["status"]
    frappe.db.set_value("UC Template", doc.name, {"provider_template_id": response["id"], "provider_status": status,
                        "approval_status": {"PENDING": "Draft", "APPROVED": "Approved", "REJECTED": "Rejected"}[status]})
    audit("WhatsApp template reviewed", target=doc.name, reason=status)
    return {"status": status}


def reset_changed_template(doc, method=None):
    previous = doc.get_doc_before_save()
    fields = ("template_revision_key", "provider_account", "language", "category", "header_text", "body", "footer_text", "quick_reply_buttons")
    if doc.channel == "WhatsApp" and previous and previous.provider_status and any(doc.get(key) != previous.get(key) for key in fields):
        doc.approval_status = "Draft"
        doc.provider_template_id = None
        doc.provider_status = None


@frappe.whitelist()
def conversation(lead, before="", query=""):
    require_lead(lead)
    query = checked_text(query, "Message search", 120, required=False)
    cursor_time, _, cursor_id = before.partition("|")
    filters = {"lead": lead, "needle": f"%{query}%", "time": get_datetime(cursor_time) if cursor_time else None,
               "key": cursor_id, "size": PAGE_SIZE + 1}
    rows = frappe.db.sql("""
        select * from (
            select concat('out-', name) as item_key, name, creation, content,
                   state, reason, provider_object_id as provider_id, variables_json as metadata,
                   0 as incoming
            from `tabUC Outbox`
            where lead=%(lead)s and channel='WhatsApp' and content like %(needle)s
            union all
            select concat('in-', name), name, creation, content, null, null, provider_object_id, null, 1
            from `tabUC Provider Event`
            where lead=%(lead)s and channel='WhatsApp' and event_type='Incoming' and content like %(needle)s
        ) as messages
        where (%(time)s is null or creation < %(time)s or (creation = %(time)s and item_key < %(key)s))
        order by creation desc, item_key desc limit %(size)s
    """, filters, as_dict=True)
    unread_after = get_user_default(f"uc_whatsapp_read:{lead}")
    unread_filters = {"lead": lead, "channel": "WhatsApp", "event_type": "Incoming"}
    if unread_after:
        unread_filters["creation"] = [">", unread_after]
    unread = frappe.db.count("UC Provider Event", unread_filters)
    items = rows[:PAGE_SIZE]
    for row in items:
        metadata = json.loads(row.pop("metadata") or "{}")
        row["quoted_message"] = metadata.get("quoted_message")
        row["reaction"] = metadata.get("reaction")
        attachment = metadata.get("attachment")
        if attachment:
            row["media"] = {key: attachment[key] for key in ("kind", "filename")}
            row["media"]["url"] = f"/api/method/university_communications.whatsapp_media.download?intent={row.name}"
    cursor = f"{items[-1].creation}|{items[-1].item_key}" if len(rows) > PAGE_SIZE else None
    return {"items": items[::-1], "before": cursor, "unread": unread}


@frappe.whitelist(methods=["POST"])
def mark_read(lead, message):
    require_lead(lead)
    creation = frappe.db.get_value("UC Provider Event", {
        "name": message, "lead": lead, "channel": "WhatsApp", "event_type": "Incoming",
    }, "creation")
    if not creation:
        frappe.throw("Choose an incoming message from this conversation.")
    key = f"uc_whatsapp_read:{lead}"
    previous = get_user_default(key)
    if not previous or get_datetime(previous) < creation:
        set_user_default(key, str(creation))
    return {"read": True}


def quoted_message(lead, key):
    kind, _, name = key.partition("-")
    filters = {"name": name, "lead": lead, "channel": "WhatsApp"}
    if kind == "in":
        filters["event_type"] = "Incoming"
        result = frappe.db.get_value("UC Provider Event", filters, ["provider_object_id", "content"], as_dict=True)
    elif kind == "out":
        result = frappe.db.get_value("UC Outbox", filters, ["provider_object_id", "content"], as_dict=True)
    else:
        result = None
    if not result or not (result.provider_object_id or "").startswith("wamid."):
        frappe.throw("The message cannot be referenced in a provider reply.")
    return {"reply_to": result.provider_object_id, "quoted_message": (result.content or "")[:240]}
