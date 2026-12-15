"""Permission-scoped record search and command palette suggestions."""
import re
from datetime import timedelta
from html import unescape

import frappe
from frappe.utils import cint, now_datetime

from university_communications.api import checked_text
from university_communications.calls import MEDIUM
from university_communications.lead_workspace import recent_leads, saved_views
from university_communications.permissions import is_manager, require_staff, visible_lead_select

PAGE_SIZE = 20
NATIVE = {
    "deals": "CRM Deal",
    "contacts": "Contact",
    "organizations": "CRM Organization",
    "crm_tasks": "CRM Task",
    "crm_notes": "FCRM Note",
}
# Doctype, title, detail and extra searchable fields. Identifiers are controlled here.
RECORDS = {
    "leads": ("CRM Lead", "lead_name", "uc_programme", ("email", "mobile_no", "organization", "uc_city", "uc_stage")),
    "deals": ("CRM Deal", "organization", "status", ("organization_name", "lead_name", "email", "mobile_no", "phone")),
    "contacts": ("Contact", "full_name", "company_name", ("email_id", "mobile_no", "phone", "first_name", "last_name")),
    "organizations": ("CRM Organization", "organization_name", "website", ("industry",)),
    "tasks": ("ToDo", "uc_task_kind", "status", ("reference_name", "description")),
    "crm_tasks": ("CRM Task", "title", "status", ("description", "reference_docname")),
    "crm_notes": ("FCRM Note", "title", "reference_doctype", ("content", "reference_docname")),
    "reference": ("UC Reference Resource", "title", "kind", ("body", "share_text")),
    "programmes": ("UC Programme", "title", "degree", ("subject", "overview")),
    "personal_notes": ("UC Personal Reference Note", "title", "archived", ("body",)),
    "calls": ("CRM Call Log", "uc_route", "status", ("id", "reference_docname", "uc_outcome")),
    "campaigns": ("UC Campaign", "title", "state", ("purpose", "channel")),
    "templates": ("UC Template", "title", "channel", ("template_revision_key", "language", "body")),
}
FILTERS = {
    "tasks": {"uc_follow_up": 1, "reference_type": "CRM Lead"},
    "programmes": {"active": 1},
    "calls": {"medium": MEDIUM, "reference_doctype": "CRM Lead"},
}
RICH_TEXT = re.compile(r"<[^>]*>")


def like(value):
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def allowed_entities():
    return [key for key, (doctype, *_rest) in RECORDS.items()
            if (key != "campaigns" or is_manager())
            and (key in {"reference", "programmes", "personal_notes"} or frappe.has_permission(doctype, "read"))]


def visible_select(doctype, fields, filters=None):
    source = frappe.get_list(doctype, fields=list(dict.fromkeys(fields)), filters=filters,
                             order_by="", run=False, limit_page_length=0)
    return source.replace("%", "%%")


def source_for(key, fields):
    doctype = RECORDS[key][0]
    if key == "reference":
        columns = ", ".join(f"r.`{field}`" for field in fields)
        return f"""select {columns} from `tabUC Reference Resource` r
            left join `tabUC Programme` p on p.name=r.programme
            where r.state='Published' and (coalesce(r.programme, '')='' or p.active=1)"""
    if key in {"programmes", "personal_notes"}:
        columns = ", ".join(f"`{field}`" for field in fields)
        condition = "active=1" if key == "programmes" else "owner=%(user)s"
        return f"select {columns} from `tab{doctype}` where {condition}"
    if key in {"crm_notes", "crm_tasks"}:
        native = visible_select(doctype, [*fields, "reference_doctype", "reference_docname"])
        leads = visible_lead_select(["name"])
        deals = visible_select("CRM Deal", ["name"]) if frappe.has_permission("CRM Deal", "read") else "select null as name"
        columns = ", ".join(f"r.`{field}`" for field in fields)
        return f"""select {columns} from ({native}) r
            where coalesce(r.reference_doctype,'')='' or
                (r.reference_doctype='CRM Lead' and r.reference_docname in ({leads})) or
                (r.reference_doctype='CRM Deal' and r.reference_docname in ({deals}))"""
    if key == "calls" and not is_manager():
        scoped = visible_select(doctype, fields, FILTERS[key])
        columns = ", ".join(f"`{field}`" for field in fields)
        return f"""{scoped} union all select {columns} from `tabCRM Call Log`
            where medium=%(medium)s and type='Incoming' and receiver=%(user)s
              and reference_doctype='CRM Lead' and coalesce(reference_docname,'')=''"""
    return visible_select(doctype, fields, FILTERS.get(key))


def record_matches(key, query, start, limit):
    _doctype, title, detail, extra = RECORDS[key]
    fields = list(dict.fromkeys(("name", title, detail, *extra)))
    indexed = [f"`{field}`" for field in fields]
    terms = query.split()[:8]
    params = {"user": frappe.session.user, "medium": MEDIUM, "query": query, "prefix": f"{like(query)}%",
              "contains": f"%{like(query)}%", "start": start, "limit": limit}
    conditions = []
    for index, term in enumerate(terms):
        params[f"token{index}"] = f"%{like(term)}%"
        matches = [f"{column} like %(token{index})s" for column in indexed]
        conditions.append(f"({' or '.join(matches)})")
    digits = re.sub(r"\D", "", query)
    phone_fields = set(fields) & {"mobile_no", "phone"}
    where = " and ".join(conditions)
    if len(digits) >= 4 and re.fullmatch(r"[\d\s()+.-]+", query) and phone_fields:
        params["digits"] = f"%{digits}%"
        phones = " or ".join(f"regexp_replace(`{field}`, '[^0-9]', '') like %(digits)s" for field in sorted(phone_fields))
        where = f"({where}) or ({phones})"
    selected = list(dict.fromkeys((f"`{title}`", f"`{detail}`", "name")))
    rows = frappe.db.sql(f"""
        select {', '.join(selected)}
        from ({source_for(key, fields)}) records
        where {where}
        order by case when `{title}`=%(query)s or name=%(query)s then 0
                 when `{title}` like %(prefix)s then 1
                 when `{title}` like %(contains)s then 2 else 3 end,
                 `{title}`, name
        limit %(limit)s offset %(start)s
    """, params, as_dict=True)
    return [
        {"id": row.name, "title": str(row.get(title) or ({"tasks": "Follow-up", "calls": "Call"}.get(key) or row.name)),
         "subtitle": ("Archived" if row.get(detail) else "My notes") if key == "personal_notes" else row.get(detail),
         "entity": key, "archived": bool(row.get("archived")) if key == "personal_notes" else False}
        for row in rows
    ]


def activity_matches(query, limit, start):
    leads = visible_lead_select(["name", "lead_name"])
    deals = visible_select("CRM Deal", ["name", "organization"]) if frappe.has_permission("CRM Deal", "read") else None
    parents = f"select name, lead_name as title, 'CRM Lead' as doctype from ({leads}) allowed_leads"
    if deals:
        parents += f" union all select name, organization, 'CRM Deal' from ({deals}) allowed_deals"
    rows = frappe.db.sql(f"""
        with parents as ({parents}), entries as (
            select n.name, n.reference_name as parent, n.reference_doctype as doctype, n.creation,
                   'Note' as kind, '' as subject, n.content, concat('note-', n.name) as anchor
              from `tabComment` n join parents p on p.name=n.reference_name and p.doctype=n.reference_doctype
             where n.comment_type='Comment'
            union all
            select n.name, n.reference_docname, n.reference_doctype, n.creation, 'CRM note', n.title, n.content,
                   concat('crm-note-', n.name)
              from `tabFCRM Note` n join parents p on p.name=n.reference_docname and p.doctype=n.reference_doctype
             where %(crm_notes)s
            union all
            select c.name, c.reference_name, c.reference_doctype, c.creation, 'Email', c.subject, c.content,
                   concat('email-', c.name)
              from `tabCommunication` c join parents p on p.name=c.reference_name and p.doctype=c.reference_doctype
             where c.communication_medium='Email' and c.communication_type='Communication'
            union all
            select o.name, o.lead, 'CRM Lead', o.creation, o.channel, '', o.content, concat('out-', o.name)
              from `tabUC Outbox` o join parents p on p.name=o.lead and p.doctype='CRM Lead'
             where o.channel in ('WhatsApp','SMS')
            union all
            select e.name, e.lead, 'CRM Lead', e.creation, 'WhatsApp', '', e.content, concat('in-', e.name)
              from `tabUC Provider Event` e join parents p on p.name=e.lead and p.doctype='CRM Lead'
             where e.channel='WhatsApp' and e.event_type='Incoming' and e.processing_state='Processed'
        )
        select e.name, e.parent, e.doctype, e.kind, e.subject, e.anchor, p.title,
               left(e.content, 16000) as content
          from entries e join parents p on p.name=e.parent and p.doctype=e.doctype
         where e.subject like %(pattern)s or e.content like %(pattern)s or e.name=%(query)s
         order by e.creation desc, e.name desc limit %(limit)s offset %(start)s
    """, {"pattern": f"%{like(query)}%", "query": query, "limit": limit, "start": start,
          "crm_notes": bool(frappe.has_permission("FCRM Note", "read"))}, as_dict=True)
    for row in rows:
        plain = " ".join(unescape(RICH_TEXT.sub(" ", row.pop("content") or "")).split())
        at = max(0, plain.lower().find(query.lower()) - 35)
        row.update(entity="activity", id=row.pop("name"), subtitle=row.kind,
                   snippet=("…" if at else "") + plain[at:at + 150] + ("…" if len(plain) > at + 150 else ""))
    return rows


@frappe.whitelist(methods=["GET"])
def results(query="", entity="", offset=0, activity=1, limit=0):
    """Search the admissions records available to the signed-in user.

    :param query: Search text, with at least two characters for record results.
    :sample: {"query": "application"}
    """
    require_staff()
    entities = [*allowed_entities(), "activity"]
    if entity and entity not in entities:
        frappe.throw("This search category is unavailable.", frappe.PermissionError)
    query = checked_text(query, "Search", 120, required=False)
    if len(query) < 2:
        return {"items": [], "entities": entities, "has_more": False}
    size = min(PAGE_SIZE, max(1, cint(limit))) if cint(limit) else PAGE_SIZE if entity else 4
    start = max(0, min(10000, cint(offset))) if entity else 0
    matches = []
    has_more = False
    for key in [entity] if entity else entities:
        if key == "activity":
            rows = activity_matches(query, size + 1, start) if cint(activity) and len(query) >= 3 else []
        else:
            rows = record_matches(key, query, start, size + 1)
        matches.extend(rows[:size])
        has_more |= len(rows) > size
    return {"items": matches, "entities": entities, "has_more": has_more}


@frappe.whitelist(methods=["GET"])
def palette(recent="[]"):
    require_staff()
    user = frappe.session.user
    today = now_datetime().date()
    next_week = today + timedelta(days=7)
    recent_rows = recent_leads(recent)
    tasks = frappe.get_list("ToDo", filters={**FILTERS["tasks"], "allocated_to": user, "status": "Open",
                           "date": ["between", [today - timedelta(days=3), next_week]]},
                           fields=["name", "reference_name", "uc_task_kind", "date"],
                           order_by="date asc, name asc", limit_page_length=5)
    due = frappe.get_list("CRM Lead", filters={"lead_owner": user, "sla_status": ["in", ["First Response Due", "Rolling Response Due"]],
                          "response_by": ["between", [now_datetime(), now_datetime() + timedelta(days=1)]]},
                          fields=["name", "lead_name", "uc_programme"], order_by="response_by asc", limit_page_length=5)
    return {
        "recent": [{"id": row.name, "title": row.lead_name, "subtitle": row.uc_programme, "entity": "leads"} for row in recent_rows],
        "upcoming": [{"id": row.name, "title": row.uc_task_kind or "Follow-up", "subtitle": str(row.date), "entity": "tasks"}
                     for row in tasks] + [{"id": row.name, "title": row.lead_name, "subtitle": "Response due",
                                           "entity": "leads"} for row in due],
        "native": {key: {"read": bool(frappe.has_permission(doctype, "read")), "create": bool(frappe.has_permission(doctype, "create"))}
                   for key, doctype in NATIVE.items()},
        "views": saved_views(),
    }
