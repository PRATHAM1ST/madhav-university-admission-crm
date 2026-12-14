"""Personal notifications in Frappe's Notification Log and scoped invalidation."""
from datetime import timedelta

import frappe
from frappe.realtime import get_user_room
from frappe.utils import now_datetime

from .domain import fingerprint
from .permissions import can_access_lead, is_manager, require_staff

APP = "university_communications"
ROUTES = {"CRM Lead": "lead", "ToDo": "task", "UC Campaign": "campaign"}


def invalidate(users, scope):
    for user in sorted(set(users) - {None, "", "Guest"}):
        # Explicit room also prevents background workers substituting a task room.
        frappe.publish_realtime("uc_workspace_update", {"scope": scope}, room=get_user_room(user), after_commit=True)


def managers():
    return set(frappe.db.sql("""
        select distinct u.name from `tabUser` u join `tabHas Role` r on r.parent=u.name and r.parenttype='User'
         where u.enabled=1 and r.role in ('Admissions Manager','System Manager')
    """, pluck=True)) | {"Administrator"}


def lead_owner(lead):
    return frappe.db.get_value("CRM Lead", lead, "lead_owner") if lead else None


def lead_changed(lead, scope="communication", user=None):
    invalidate({lead_owner(lead), user, *managers()}, scope)


def task_changed(doc, method=None):
    if doc.reference_type == "CRM Lead" and doc.uc_follow_up:
        lead_changed(doc.reference_name, "workflow", doc.allocated_to)


def note_changed(doc, method=None):
    if doc.reference_doctype == "CRM Lead" and doc.comment_type == "Comment":
        lead_changed(doc.reference_name, "workflow")


def notify(kind, doctype, name, users, *, source=None, details=None):
    if doctype not in ROUTES or not name or frappe.flags.in_install:
        return
    for user in sorted(set(users) - {None, "", "Guest"}):
        if not frappe.db.get_value("User", user, "enabled"):
            continue
        if doctype == "CRM Lead" and not can_access_lead(name, user):
            continue
        if doctype == "UC Campaign" and not is_manager(user):
            continue
        key = "uc-" + fingerprint([user, kind, doctype, name, source])[:32] if source else "uc-" + frappe.generate_hash(length=32)
        if frappe.db.exists("Notification Log", key):
            continue
        record = frappe.get_doc({
            "doctype": "Notification Log", "name": key, "app": APP, "for_user": user,
            "title": kind, "subject": kind, "type": "Alert", "read": 0,
            "document_type": doctype, "document_name": name, "description": details,
        })
        record.set_user_and_timestamp()
        # Store the native in-app record without invoking automatic notification email.
        record.db_insert(ignore_if_duplicate=True)
        invalidate([user], "notifications")


def visibility():
    lead_sql = frappe.get_list("CRM Lead", fields=["name"], order_by="", limit_page_length=0, run=False)
    campaign_clause = ""
    if is_manager():
        campaign_sql = frappe.get_list("UC Campaign", fields=["name"], order_by="", limit_page_length=0, run=False)
        campaign_clause = f"or (n.document_type='UC Campaign' and n.document_name in ({campaign_sql}))"
    task_owner = "" if is_manager() else "and t.allocated_to=%(user)s"
    return f"""n.app=%(app)s and n.for_user=%(user)s and (
        (n.document_type='CRM Lead' and n.document_name in ({lead_sql}))
        or (n.document_type='ToDo' and n.document_name in (
            select t.name from `tabToDo` t where t.reference_type='CRM Lead' and t.uc_follow_up=1
              {task_owner} and t.reference_name in ({lead_sql})
        )) {campaign_clause}
    )"""


@frappe.whitelist()
def inbox():
    require_staff()
    params = {"app": APP, "user": frappe.session.user}
    where = visibility()
    items = frappe.db.sql(f"""
        select n.name, n.title, n.creation, n.read, n.document_type, n.document_name
          from `tabNotification Log` n where {where}
         order by n.creation desc, n.name desc limit 40
    """, params, as_dict=True)
    unread = frappe.db.sql(f"select count(*) from `tabNotification Log` n where {where} and n.read=0", params)[0][0]
    return {"items": items, "unread": unread}


@frappe.whitelist(methods=["POST"])
def mark_read(name=None):
    require_staff()
    params = {"app": APP, "user": frappe.session.user, "name": name}
    where = visibility()
    if name:
        where += " and n.name=%(name)s"
        if not frappe.db.sql(f"select n.name from `tabNotification Log` n where {where}", params):
            frappe.throw("This notification is unavailable.", frappe.PermissionError)
    frappe.db.sql(f"update `tabNotification Log` n set n.read=1 where {where} and n.read=0", params)
    invalidate([params["user"]], "notifications")
    return {"saved": True}


def sweep_reminders():
    now = now_datetime()
    for kind, comparison in (("Overdue follow-up", "<"), ("Follow-up reminder", ">=")):
        rows = frappe.db.sql(f"""
            select t.name, t.allocated_to, date_format(t.uc_due_at,'%%Y-%%m-%%d %%H:%%i:%%s') due
              from `tabToDo` t join `tabCRM Lead` l on l.name=t.reference_name
              join `tabUser` u on u.name=t.allocated_to and u.enabled=1
             where t.reference_type='CRM Lead' and t.uc_follow_up=1 and t.status='Open'
               and t.allocated_to=l.lead_owner and t.uc_due_at {comparison} %(now)s and t.uc_due_at <= %(soon)s
               and not exists (select 1 from `tabNotification Log` n where n.app=%(app)s
                    and n.for_user=t.allocated_to and n.document_type='ToDo' and n.document_name=t.name
                    and n.title=%(kind)s and n.description=date_format(t.uc_due_at,'%%Y-%%m-%%d %%H:%%i:%%s'))
             order by t.uc_due_at, t.name limit 100
        """, {"now": now, "soon": now + timedelta(hours=1), "app": APP, "kind": kind}, as_dict=True)
        for row in rows:
            notify(kind, "ToDo", row.name, [row.allocated_to], source=row.due, details=row.due)
