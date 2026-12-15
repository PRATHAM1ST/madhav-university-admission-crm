"""Role-scoped performance views and manager review workflow."""
from datetime import date, timedelta

import frappe
from frappe.utils import now_datetime

from university_communications import performance_metrics as metrics
from university_communications.api import checked_text
from university_communications.permissions import is_manager, require_manager, require_staff
from university_communications.policy import audit

KINDS = ("Feedback", "Recognition", "Flag")
CATEGORIES = ("Lead management", "Follow-ups", "Calling", "Messaging", "Documentation", "Other")
VISIBILITIES = ("Managers only", "Shared")
REVIEW_FIELDS = ["name", "counsellor", "reviewed_by", "creation", "kind", "category", "title",
                 "feedback", "period_start", "period_end", "visibility", "state", "resolved_by",
                 "resolved_at", "resolution"]


def track_lead(doc, method=None):
    from university_communications.notifications import invalidate, lead_changed, notify

    previous = doc.get_doc_before_save()
    if not previous:
        lead_changed(doc.name, "workflow")
        if doc.lead_owner != frappe.session.user:
            notify("Lead assigned", "CRM Lead", doc.name, [doc.lead_owner], source=doc.name)
        return
    if previous.lead_owner != doc.lead_owner:
        from university_communications.assignments import transfer_open_responsibility

        transfer_open_responsibility(doc, previous.lead_owner)
        event = audit("Lead assigned", lead=doc.name, target=doc.name, subject_user=doc.lead_owner,
                      before_value=previous.lead_owner, after_value=doc.lead_owner,
                      reason=f"{previous.lead_owner or 'Unassigned'} → {doc.lead_owner or 'Unassigned'}")
        invalidate([previous.lead_owner], "access")
        notify("Lead assigned", "CRM Lead", doc.name, [doc.lead_owner], source=event.name)
    if previous.uc_stage != doc.uc_stage:
        audit("Stage changed", lead=doc.name, target=doc.name, subject_user=doc.lead_owner,
              before_value=previous.uc_stage, after_value=doc.uc_stage)
    lead_changed(doc.name, "workflow")


def track_follow_up(doc, method=None):
    if not doc.uc_follow_up or doc.reference_type != "CRM Lead":
        return
    previous = doc.get_doc_before_save()
    if doc.status == "Closed":
        if previous and previous.status != "Closed":
            doc.uc_completed_by = frappe.session.user
            doc.uc_completed_at = now_datetime()
            doc.uc_due_at_completion = doc.uc_due_at
        else:
            doc.uc_completed_by = previous.uc_completed_by if previous else None
            doc.uc_completed_at = previous.uc_completed_at if previous else None
            doc.uc_due_at_completion = previous.uc_due_at_completion if previous else None
    else:
        doc.uc_completed_by = None
        doc.uc_completed_at = None
        doc.uc_due_at_completion = None


def period(start=None, end=None):
    today = now_datetime().date()
    try:
        last = date.fromisoformat(end) if end else today
        first = date.fromisoformat(start) if start else last - timedelta(days=29)
    except (ValueError, TypeError, OverflowError):
        frappe.throw("Enter valid start and end dates.")
    if last > today or first > last or (last - first).days > 365:
        frappe.throw("Choose up to 366 days ending today or earlier.")
    return first, last


def team():
    return frappe.db.sql("""
        select u.name, u.full_name, u.uc_admissions_designation as designation, u.enabled
        from `tabUser` u
        where exists (select 1 from `tabHas Role` r where r.parent=u.name
            and r.parenttype='User' and r.role='Admissions Counsellor')
        order by u.enabled desc, u.full_name, u.name
    """, as_dict=True)


def require_subject(counsellor):
    require_staff()
    if counsellor != frappe.session.user:
        require_manager()
    if not frappe.db.exists("User", counsellor) or "Admissions Counsellor" not in frappe.get_roles(counsellor):
        frappe.throw("Choose an admissions counsellor.")
    return counsellor


def blank_activity():
    return {
        **dict.fromkeys(metrics.COUNTS, 0), "leads_worked": 0, "leads_reached": 0,
        "applications": 0, "admissions": 0, "average_seconds": None,
        "responses": 0, "first_outreach_minutes": None,
    }


@frappe.whitelist()
def report(start=None, end=None, counsellor=None):
    require_staff()
    first, last = period(start, end)
    manager = is_manager()
    if manager:
        people = team()
        subject = require_subject(counsellor) if counsellor else people[0].name if people else None
    else:
        subject = require_subject(counsellor or frappe.session.user)
        people = [frappe.db.get_value("User", subject, ["name", "full_name", "enabled",
                                     "uc_admissions_designation as designation"], as_dict=True)]
    names = [row.name for row in people]
    activity = metrics.summaries(names, first, last)
    portfolios = metrics.portfolios(names)
    flag_counts = {}
    if manager and names:
        flag_counts = dict(frappe.db.sql("""
            select counsellor, count(*) from `tabUC Performance Review`
            where state='Open' and kind='Flag' and counsellor in %s
            group by counsellor
        """, (tuple(names),)))
    for row in people:
        row["activity"] = activity.get(row.name, blank_activity())
        row["portfolio"] = portfolios[row.name]
        if manager:
            row["open_flags"] = flag_counts.get(row.name, 0)
    return {
        "start": first, "end": last, "team": people if manager else [],
        "person": next((row for row in people if row.name == subject), None),
        **(metrics.details(subject, first, last) if subject else {}),
    }


@frappe.whitelist()
def reviews(counsellor=None):
    subject = require_subject(counsellor or frappe.session.user)
    filters = {"counsellor": subject}
    if not is_manager():
        filters["visibility"] = "Shared"
    rows = frappe.get_all("UC Performance Review", filters=filters, fields=REVIEW_FIELDS,
                          order_by="creation desc", limit_page_length=0)
    names = {row.reviewed_by for row in rows} | {row.resolved_by for row in rows if row.resolved_by}
    people = {row.name: row.full_name for row in frappe.get_all(
        "User", filters={"name": ["in", list(names)]}, fields=["name", "full_name"],
    )} if names else {}
    for row in rows:
        row["reviewer_name"] = people.get(row.reviewed_by, row.reviewed_by)
        row["resolver_name"] = people.get(row.resolved_by)
    return {"items": rows, "kinds": KINDS, "categories": CATEGORIES, "visibilities": VISIBILITIES}


@frappe.whitelist(methods=["POST"])
def save_review(counsellor, kind, category, title, feedback, start, end, visibility="Managers only"):
    """Save feedback, recognition, or a performance flag for a counsellor.

    :param kind: Type of review being recorded.
    :example kind: "Feedback"
    :choices kind: ["Feedback", "Recognition", "Flag"]
    :choices visibility: ["Managers only", "Shared"]
    """
    require_manager()
    subject = require_subject(counsellor)
    first, last = period(start, end)
    if kind not in KINDS or category not in CATEGORIES or visibility not in VISIBILITIES:
        frappe.throw("Choose a review type, category and visibility.")
    doc = frappe.get_doc({
        "doctype": "UC Performance Review", "counsellor": subject, "reviewed_by": frappe.session.user,
        "kind": kind, "category": category, "title": checked_text(title, "Title", 120),
        "feedback": checked_text(feedback, "Feedback", 2000), "period_start": first,
        "period_end": last, "visibility": visibility, "state": "Open" if kind == "Flag" else None,
    }).insert(ignore_permissions=True)
    audit("Performance review saved", target=doc.name, subject_user=subject)
    return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def resolve_flag(name, resolution=""):
    require_manager()
    doc = frappe.get_doc("UC Performance Review", name, for_update=True)
    if doc.kind != "Flag":
        frappe.throw("Choose a performance flag.")
    if doc.state == "Resolved":
        return {"name": doc.name, "state": doc.state}
    doc.update({
        "state": "Resolved", "resolved_at": now_datetime(), "resolved_by": frappe.session.user,
        "resolution": checked_text(resolution, "Resolution", 1000, required=False),
    })
    doc.save(ignore_permissions=True)
    audit("Performance flag resolved", target=doc.name, subject_user=doc.counsellor)
    return {"name": doc.name, "state": doc.state}
