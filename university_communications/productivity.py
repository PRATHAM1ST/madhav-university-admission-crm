"""A counsellor's queue and the native ToDos behind it."""
from datetime import datetime, time, timedelta
from html import escape

import frappe
from frappe.defaults import get_user_default
from frappe.utils import cint, get_datetime, now_datetime

from university_communications.api import checked_text
from university_communications.domain import INACTIVE_STAGES, fingerprint
from university_communications.performance_metrics import summaries
from university_communications.permissions import is_manager, require_lead, require_staff

KINDS = ("Follow-up", "Callback", "Appointment", "Application deadline", "Missing documents")
PRIORITIES = ("High", "Medium", "Low")
TASK_FIELDS = ["name", "reference_name", "allocated_to", "description", "priority", "date",
               "status", "uc_due_at", "uc_task_kind", "uc_completion_outcome", "uc_completed_at"]
LIMIT = 12


def task_kind(row):
    if row.uc_task_kind in KINDS:
        return row.uc_task_kind
    # Older call summaries created a standard ToDo with the call outcome as its first line.
    return "Callback" if (row.description or "").startswith((
        "Incoming call · Callback requested", "Outgoing call · Callback requested",
    )) else "Follow-up"


def due_time(value):
    try:
        due = datetime.fromisoformat(str(value)) if "T" in str(value) or " " in str(value) else None
        if due is None or due.tzinfo is not None or due <= now_datetime():
            raise ValueError
    except ValueError:
        frappe.throw("Choose a future date and time in the campus time zone.")
    return due


def task_summary(row, lead):
    return {
        "task": row.name, "lead": row.reference_name, "lead_name": lead.lead_name,
        "programme": lead.uc_programme, "assignee": row.allocated_to, "notes": row.description,
        "kind": task_kind(row), "status": row.status, "priority": row.priority,
        "due": row.uc_due_at, "date": row.date,
        "outcome": row.uc_completion_outcome, "completed_at": row.uc_completed_at,
    }


def check_task_permission(row, lead_id, *, write=False):
    if (row.reference_type != "CRM Lead" or row.reference_name != lead_id or not row.uc_follow_up
            or (row.allocated_to != frappe.session.user and not is_manager())):
        frappe.throw("This admissions task is unavailable.", frappe.PermissionError)
    row.check_permission("write" if write else "read")


def permitted_task(name, *, write=False):
    require_staff()
    stub = frappe.db.get_value("ToDo", {"name": name, "reference_type": "CRM Lead"},
                               ["reference_name", "uc_follow_up"], as_dict=True)
    if not stub or not stub.reference_name:
        frappe.throw("This admissions task is unavailable.", frappe.PermissionError)
    # Lock the lead first, matching reassignment and the lead workspace.
    lead = require_lead(stub.reference_name, write=write, for_update=write)
    if not stub.uc_follow_up:
        frappe.throw("This task is not an admissions follow-up.")
    row = frappe.get_doc("ToDo", name, for_update=write)
    check_task_permission(row, lead.name, write=write)
    return row, lead


def sync_next_follow_up(lead):
    next_due = frappe.db.get_value("ToDo", {
        "reference_type": "CRM Lead", "reference_name": lead, "status": "Open", "uc_follow_up": 1,
        "uc_due_at": ["is", "set"],
    }, "uc_due_at", order_by="uc_due_at asc", for_update=True)
    frappe.db.set_value("CRM Lead", lead, "uc_next_follow_up", next_due, update_modified=False)


@frappe.whitelist()
def task(name):
    row, lead = permitted_task(name)
    return task_summary(row, lead)


@frappe.whitelist(methods=["POST"])
def create_task(lead, due, kind="Follow-up", priority="Medium", notes="", request_key=None):
    """Create an admissions follow-up task.

    :param kind: Follow-up category for the counsellor's work queue.
    :example kind: "Follow-up"
    :choices kind: ["Follow-up", "Callback", "Appointment", "Application deadline", "Missing documents"]
    :sample: {"notes": "Ask whether the documents are ready."}
    """
    applicant = require_lead(lead, write=True, for_update=True)
    if not applicant.lead_owner:
        frappe.throw("Assign this enquiry before scheduling a follow-up.")
    if kind not in KINDS or priority not in PRIORITIES:
        frappe.throw("Choose a valid task type and priority.")
    notes = checked_text(notes, "Task notes", 2000, required=False)
    request_key = checked_text(request_key, "Request key", 100, required=False)
    name = ("uc-" + fingerprint({"user": frappe.session.user, "lead": lead, "key": request_key})[:32]
            if request_key else None)
    if name and frappe.db.get_value("ToDo", name, "name", for_update=True):
        row = frappe.get_doc("ToDo", name, for_update=True)
        check_task_permission(row, lead)
        return {"name": row.name}
    due = due_time(due)
    row = frappe.get_doc({
        "doctype": "ToDo", "reference_type": "CRM Lead", "reference_name": lead,
        "assigned_by": frappe.session.user, "allocated_to": applicant.lead_owner,
        "status": "Open", "priority": priority, "description": escape(notes or kind),
        "date": due.date(), "uc_due_at": due, "uc_follow_up": 1, "uc_task_kind": kind,
    }).insert(set_name=name)
    sync_next_follow_up(lead)
    return {"name": row.name}


@frappe.whitelist(methods=["POST"])
def reschedule_task(name, due, priority=None, notes=None):
    row, lead = permitted_task(name, write=True)
    if row.status != "Open":
        frappe.throw("Only an open task can be rescheduled.")
    due = due_time(due)
    row.date = due.date()
    row.uc_due_at = due
    if priority is not None:
        if priority not in PRIORITIES:
            frappe.throw("Choose a valid task priority.")
        row.priority = priority
    if notes is not None:
        row.uc_task_kind = task_kind(row)
        row.description = escape(checked_text(notes, "Task notes", 2000, required=False) or row.uc_task_kind)
    row.save()
    sync_next_follow_up(lead.name)
    return {"name": row.name}


@frappe.whitelist(methods=["POST"])
def finish_task(name, outcome=""):
    row, lead = permitted_task(name, write=True)
    if row.status == "Closed":
        return {"name": row.name}
    if row.status != "Open":
        frappe.throw("Only an open task can be completed.")
    row.uc_completion_outcome = checked_text(outcome, "Completion outcome", 500, required=False)
    row.status = "Closed"
    row.save()
    sync_next_follow_up(lead.name)
    return {"name": row.name}


@frappe.whitelist(methods=["POST"])
def add_counselling_note(lead, discussion, outcome, next_action=""):
    row = require_lead(lead, write=True, for_update=True)
    fields = [("Discussion", checked_text(discussion, "Discussion", 1400)),
              ("Outcome", checked_text(outcome, "Outcome", 300)),
              ("Next action", checked_text(next_action, "Next action", 250, required=False))]
    content = "Counselling note\n" + "\n".join(f"{label}: {value}" for label, value in fields if value)
    return {"name": row.add_comment("Comment", escape(content)).name}


@frappe.whitelist()
def lead_tasks(lead):
    applicant = require_lead(lead)
    filters = {"reference_type": "CRM Lead", "reference_name": lead, "uc_follow_up": 1, "status": "Open"}
    if not is_manager():
        filters["allocated_to"] = frappe.session.user
    rows = frappe.get_list("ToDo", filters=filters, fields=TASK_FIELDS,
                           order_by="uc_due_at asc, date asc, name asc", limit_page_length=100)
    return {"name": applicant.name, "lead_name": applicant.lead_name,
            "tasks": [task_summary(row, applicant) for row in rows]}


def action(row, rank, reason, when, panel="activity"):
    return {**row, "rank": rank, "reason": reason, "when": when, "panel": panel}


def task_action(row, now):
    due = row["due"] or (datetime.combine(row["date"], time.max) if row["date"] else None)
    panel = "calling" if row["kind"] == "Callback" else "activity"
    if due and due < now:
        rank = 0 if row["kind"] == "Callback" else 3
        reason = "Callback is overdue" if rank == 0 else f'{row["kind"]} is overdue'
    elif due and due.date() == now.date():
        rank, reason = 4, f'{row["kind"]} is due today'
    elif due and row["kind"] == "Application deadline" and due.date() <= now.date() + timedelta(days=14):
        rank, reason = 5, "Application deadline is within 14 days"
    elif row["kind"] == "Missing documents":
        rank, reason = 6, "Applicant documents are pending"
    else:
        rank, reason = 8, "Scheduled " + row["kind"].lower() if due else "Follow-up needs a due time"
    return action(row, rank, reason, due, panel)


def queue_key(row):
    return (row["rank"], PRIORITIES.index(row["priority"]) if row.get("priority") in PRIORITIES else 1,
            row["when"] or datetime.max, row["lead"], row.get("task") or row.get("source") or "")


def assigned_leads(params):
    return frappe.db.sql("""
        select l.name as lead, l.lead_name, l.uc_programme as programme,
            coalesce(max(a.occurred_at), l.creation) as assigned_at
        from `tabCRM Lead` l
        left join `tabUC Access Audit` a on a.lead=l.name and a.action='Lead assigned'
            and a.subject_user=%(user)s
        where l.lead_owner=%(user)s and coalesce(l.uc_stage, '') not in %(inactive)s
        group by l.name, l.lead_name, l.uc_programme, l.creation
        having assigned_at >= %(since)s
        order by assigned_at desc, l.name asc
    """, params, as_dict=True)


def unread_replies(params):
    rows = frappe.db.sql("""
        select l.name as lead, l.lead_name, l.uc_programme as programme, max(e.creation) as latest
        from `tabUC Provider Event` e inner join `tabCRM Lead` l on l.name=e.lead
        where l.lead_owner=%(user)s and e.channel='WhatsApp' and e.event_type='Incoming'
        group by l.name, l.lead_name, l.uc_programme
        order by latest desc, l.name asc
    """, params, as_dict=True)
    unread = []
    for row in rows:
        last_read = get_user_default(f"uc_whatsapp_read:{row.lead}")
        if not last_read or row.latest > get_datetime(last_read):
            unread.append(action(row, 1, "Unread WhatsApp reply", row.latest, "whatsapp"))
    return unread


def missed_calls(params):
    rows = frappe.db.sql("""
        select l.name as lead, l.lead_name, l.uc_programme as programme,
            max(coalesce(c.start_time, c.creation)) as latest
        from `tabCRM Call Log` c inner join `tabCRM Lead` l on l.name=c.reference_docname
        where l.lead_owner=%(user)s and c.reference_doctype='CRM Lead'
          and c.type='Incoming' and c.status in ('No Answer', 'Busy')
          and coalesce(c.start_time, c.creation) >= %(since)s
          and not exists (
            select 1 from `tabCRM Call Log` done where done.reference_doctype='CRM Lead'
              and done.reference_docname=l.name and done.status='Completed'
              and coalesce(done.start_time, done.creation) > coalesce(c.start_time, c.creation)
          )
        group by l.name, l.lead_name, l.uc_programme
        order by latest desc, l.name asc
    """, params, as_dict=True)
    return [action(row, 7, "Missed incoming call awaits a return call", row.latest, "calling") for row in rows]


def priority_leads(params):
    rows = frappe.db.sql("""
        select l.name as lead, l.lead_name, l.uc_programme as programme, l.creation,
            l.uc_stage='New' and not exists (
                select 1 from `tabUC Outbox` o where o.lead=l.name
                  and ((o.channel='Voice' and o.state='Completed') or o.state in ('Delivered', 'Read'))
            ) and not exists (
                select 1 from `tabCRM Call Log` c where c.reference_doctype='CRM Lead'
                  and c.reference_docname=l.name and c.status='Completed'
            ) as awaiting_first_contact
        from `tabCRM Lead` l where l.lead_owner=%(user)s and l.uc_priority='High'
          and coalesce(l.uc_stage, '') not in %(inactive)s
        order by awaiting_first_contact desc, l.creation asc, l.name asc
    """, params, as_dict=True)
    return [action(row, 2, "High-priority enquiry awaiting first contact" if row.awaiting_first_contact
                   else "High-priority enquiry", row.creation, "calling") for row in rows]


@frappe.whitelist()
def dashboard(task_offset=0):
    require_staff()
    frappe.has_permission("CRM Lead", "read", throw=True)
    user = frappe.session.user
    now = now_datetime()
    params = {"user": user, "since": now.date() - timedelta(days=6), "inactive": INACTIVE_STAGES}
    tasks = frappe.db.sql("""
        select t.name, t.reference_name, t.allocated_to, t.description, t.priority, t.date, t.status,
            t.uc_due_at, t.uc_task_kind, t.uc_completion_outcome, t.uc_completed_at,
            l.lead_name, l.uc_programme
        from `tabToDo` t inner join `tabCRM Lead` l on l.name=t.reference_name
        where l.lead_owner=%(user)s and t.allocated_to=%(user)s
          and t.reference_type='CRM Lead' and t.uc_follow_up=1 and t.status='Open'
        order by t.uc_due_at asc, t.date asc, t.name asc
    """, params, as_dict=True)
    task_rows = sorted([task_action(task_summary(row, row), now) for row in tasks], key=queue_key)
    assigned = [action(row, 8, "Assigned in the last seven calendar days", row.assigned_at)
                for row in assigned_leads(params)]
    unread = unread_replies(params)
    missed = missed_calls(params)
    high = priority_leads(params)
    document_tasks = {row["lead"] for row in task_rows if row["kind"] == "Missing documents"}
    documents = frappe.get_list("CRM Lead", filters={
        "lead_owner": user, "uc_document_status": "Pending", "uc_stage": ["not in", INACTIVE_STAGES],
    }, fields=["name as lead", "lead_name", "uc_programme as programme", "creation"],
       order_by="creation asc, name asc", limit_page_length=0)
    documents = [action(row, 6, "Applicant documents are pending", row.creation)
                 for row in documents if row.lead not in document_tasks]
    groups = {
        "today": [row for row in task_rows if row["when"] and row["when"].date() == now.date()],
        "overdue": [row for row in task_rows if row["rank"] in (0, 3)],
        "assigned": assigned, "whatsapp": unread, "missed": missed,
        "callbacks": [row for row in task_rows if row["kind"] == "Callback"],
        "priority": high, "appointments": [row for row in task_rows if row["kind"] == "Appointment"
                                            and row["when"] and row["when"] >= now],
        "tasks": task_rows,
    }
    metrics = summaries([user], params["since"], now.date()).get(user, {})
    callback_leads = {row["lead"] for row in groups["callbacks"]}
    queued = (task_rows + unread + [row for row in high if row["awaiting_first_contact"]]
              + documents + [row for row in missed if row["lead"] not in callback_leads])
    task_offset = min(max(0, cint(task_offset)), max(0, (len(task_rows) - 1) // LIMIT * LIMIT))
    sections = {key: {"items": rows[:LIMIT], "count": len(rows)} for key, rows in groups.items()}
    sections["tasks"]["items"] = task_rows[task_offset:task_offset + LIMIT]
    sections["tasks"]["offset"] = task_offset
    sections["tasks"]["next"] = task_offset + LIMIT if task_offset + LIMIT < len(task_rows) else None
    return {
        "queue": sorted(queued, key=queue_key)[:LIMIT], "queue_count": len(queued),
        "groups": sections, "page_size": LIMIT,
        "performance": {key: metrics.get(key, 0) for key in ("leads_reached", "calls", "messages", "completed", "on_time")},
    }
