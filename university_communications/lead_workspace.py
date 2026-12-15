"""Lead views and admissions commands over native CRM Lead."""
import csv
import io
from datetime import date, timedelta

import frappe
from frappe.defaults import get_user_default, set_user_default
from frappe.utils import cint, now_datetime

from .api import LEAD_FIELDS, checked_text, create_lead, parse
from .domain import INACTIVE_STAGES, LOST_REASONS, STAGES, fingerprint, normalize_phone
from .permissions import is_manager, require_lead, require_manager, require_staff
from .policy import audit

PAGE_SIZE = 50
PROFILE_FIELDS = {
    "uc_programme": 120, "uc_cycle": 40, "uc_city": 80, "uc_source_label": 80,
    "uc_campus": 100, "uc_previous_institution": 140, "uc_qualification": 100,
    "uc_academic_background": 1000, "uc_academic_score": 40, "uc_guardian_role": 20,
    "uc_guardian_name": 100, "uc_guardian_phone": 40, "uc_contact_preference": 20,
    "uc_scholarship_interest": 1, "uc_document_status": 20, "uc_next_action": 140,
}
LIST_FIELDS = [*LEAD_FIELDS, "creation", "uc_campus", "uc_document_status"]
VIEWS = ("all", "mine", "intake", "new", "hot", "today", "overdue", "uncontacted",
         "recent", "application", "documents", "admitted", "lost", "assigned")
ORDERS = {
    "updated": "modified desc, name desc", "newest": "creation desc, name desc",
    "name": "lead_name asc, name asc", "due": "uc_next_follow_up asc, name asc",
}
FILTER_FIELDS = {
    "stage": "uc_stage", "priority": "uc_priority", "programme": "uc_programme",
    "intake": "uc_cycle", "source": "uc_source_label", "city": "uc_city",
    "campus": "uc_campus", "owner": "lead_owner",
}
COLUMNS = ("programme", "stage", "source", "due", "owner", "intake", "priority", "campus", "documents", "contact")
CSV_FIELDS = ("first_name", "last_name", "programme", "phone", "email", "city", "cycle", "source")
SAVED_KEY = "uc_lead_views_v1"


def last_contacts(names=None):
    # Call connections and simulated messaging events are the source of truth.
    # Filter by selected names first on list/detail reads so the activity tables stay bounded.
    if names is not None and not names:
        return {}
    if names is not None:
        field_filter = "in %(names)s"
        params = {"names": tuple(names)}
    elif is_manager():
        field_filter = "is not null"
        params = {}
    else:
        field_filter = "in (select name from `tabCRM Lead` where lead_owner = %(owner)s)"
        params = {"owner": frappe.session.user}
    return dict(frappe.db.sql(f"""
        select lead, max(occurred_at) from (
            select lead, max(occurred_at) as occurred_at from `tabUC Provider Event`
            where lead {field_filter} and channel in ('WhatsApp', 'SMS')
              and (event_type='Incoming' or normalized_status in ('Delivered', 'Read'))
            group by lead
            union all
            select reference_docname, max(uc_connected_at) from `tabCRM Call Log`
            where reference_doctype='CRM Lead' and reference_docname {field_filter} and uc_connected_at is not null
            group by reference_docname
        ) contact group by lead
    """, params))


def rules(options):
    filters = []
    for key, field in FILTER_FIELDS.items():
        if value := checked_text(options.get(key), key.title(), 140, required=False):
            filters.append([field, "=", value])
    for key, operator in (("start", ">="), ("end", "<")):
        if value := options.get(key):
            try:
                boundary = date.fromisoformat(value)
            except (TypeError, ValueError):
                frappe.throw("Choose a valid date range.")
            filters.append(["creation", operator, boundary + timedelta(days=key == "end")])
    search = checked_text(options.get("search"), "Search", 120, required=False)
    matches = [[field, "like", f"%{search}%"] for field in ("lead_name", "uc_programme", "mobile_no", "email")] if search else []
    return filters, matches


def scope(view, contacts=None, team=None):
    from .assignments import counsellors

    today = now_datetime().date()
    if view == "mine" or view == "assigned" and not is_manager():
        return [["lead_owner", "=", frappe.session.user]]
    if view in ("intake", "assigned"):
        if not is_manager():
            return [["name", "=", ""]]
        team = team if team is not None else [user.name for user in counsellors()]
        if not team:
            return [] if view == "intake" else [["name", "=", ""]]
        return [["lead_owner", "not in" if view == "intake" else "in", team]]
    if view in ("today", "overdue"):
        result = [["uc_stage", "not in", list(INACTIVE_STAGES)], ["uc_next_follow_up", "is", "set"]]
        if view == "today":
            result.append(["uc_next_follow_up", ">=", today])
        return [*result, ["uc_next_follow_up", "<", today + timedelta(days=view == "today")]]
    if view in ("recent", "uncontacted"):
        contacts = last_contacts() if contacts is None else contacts
        if view == "recent":
            after = now_datetime() - timedelta(days=7)
            return [["name", "in", [name for name, stamp in contacts.items() if stamp and stamp >= after] or [""]]]
        return [["uc_stage", "=", "New"], *([["name", "not in", list(contacts)]] if contacts else [])]
    return {
        "new": [["uc_stage", "=", "New"]], "hot": [["uc_priority", "=", "High"]],
        "application": [["uc_stage", "=", "Application"]],
        "documents": [["uc_document_status", "=", "Pending"]],
        "admitted": [["uc_stage", "=", "Admitted"]],
        "lost": [["uc_stage", "=", "Not interested"]],
    }.get(view, [])


def results(options, offset, limit, *, counts=False):
    from .assignments import counsellors

    view = options.get("view") or "all"
    order = ORDERS.get(options.get("sort") or "updated")
    if view not in VIEWS or not order:
        frappe.throw("Choose a valid lead view or sort order.")
    filters, search = rules(options)
    if "intake" == view:
        require_manager()
    team = [user.name for user in counsellors()] if is_manager() and (counts or view in ("intake", "assigned")) else None
    contacts = last_contacts() if counts or view in ("uncontacted", "recent") else None
    rows = frappe.get_list(
        "CRM Lead", fields=LIST_FIELDS, filters=filters + scope(view, contacts, team),
        or_filters=search, order_by=order, limit_start=offset, limit_page_length=limit,
    )
    owners = {row.lead_owner for row in rows if row.lead_owner}
    owner_names = {row.name: row.full_name for row in frappe.get_all(
        "User", filters={"name": ["in", list(owners)]}, fields=["name", "full_name"],
    )} if owners else {}
    contact_times = contacts if contacts is not None else last_contacts([row.name for row in rows])
    for row in rows:
        row["assigned_name"] = owner_names.get(row.lead_owner)
        row["last_contact"] = contact_times.get(row.name)
    totals = {}
    if counts:
        for key in VIEWS:
            if key != "intake" or is_manager():
                totals[key] = frappe.get_list(
                    "CRM Lead", fields=["count(name) as total"], filters=filters + scope(key, contacts, team),
                    or_filters=search, order_by="", limit_page_length=1,
                )[0].total
    return rows, totals


@frappe.whitelist()
def list_view(offset=0, include_counts=1, **options):
    """List leads using saved views, sorting and workspace filters.

    :option view: Saved view key. Use all for all accessible leads or mine for assigned leads.
    :example view: "all"
    :option sort: Sort order key. Use updated, newest, name, or due.
    :example sort: "updated"
    :option search: Search across the fields shown in the lead list.
    :example search: "Asha"
    :option stage: Admissions stage filter.
    :option priority: Lead priority filter.
    :option programme: Admissions programme filter.
    :option intake: Admission cycle filter.
    :option source: Enquiry source filter.
    :option city: Applicant city filter.
    :option campus: Applicant campus filter.
    :option owner: Frappe user ID of the assigned counsellor.
    :example owner: "counsellor@example.test"
    :option start: First enquiry creation date to include.
    :option end: Last enquiry creation date to include.
    :sample: {"view": "all", "sort": "updated", "search": "Asha"}
    """
    require_staff()
    rows, counts = results(options, max(0, cint(offset)), PAGE_SIZE + 1, counts=bool(cint(include_counts)))
    return {"items": rows[:PAGE_SIZE], "has_more": len(rows) > PAGE_SIZE, "counts": counts}


@frappe.whitelist()
def recent_leads(names):
    require_staff()
    names = parse(names)
    if not isinstance(names, list) or len(names) > 8 or not all(isinstance(name, str) for name in names):
        frappe.throw("Choose up to eight recent leads.")
    if not names:
        return []
    rows = frappe.get_list("CRM Lead", filters={"name": ["in", names]},
                           fields=["name", "lead_name", "uc_programme"], limit_page_length=8)
    by_name = {row.name: row for row in rows}
    return [by_name[name] for name in dict.fromkeys(names) if name in by_name]


def change_stage(doc, stage, previous=None, lost_reason=None):
    if stage not in STAGES:
        frappe.throw("Choose a valid admission stage.")
    if previous is not None and previous != (doc.uc_stage or "New"):
        frappe.throw("The stage changed since you opened the lead. Review it and try again.")
    if stage == "Not interested" and doc.uc_stage != stage and lost_reason not in LOST_REASONS:
        frappe.throw("Choose a reason for closing the enquiry.")
    doc.uc_stage = stage
    if lost_reason is not None:
        doc.uc_lost_reason = lost_reason
    doc.save()


@frappe.whitelist(methods=["POST"])
def move(name, stage, previous=None, lost_reason=None):
    change_stage(require_lead(name, write=True, for_update=True), stage, previous, lost_reason)
    return {"name": name, "stage": stage}


@frappe.whitelist(methods=["POST"])
def bulk_move(leads, stage, lost_reason=None):
    """Move selected enquiries to an admissions stage.

    :param leads: Object mapping each CRM Lead ID to the stage shown before the move.
    :example leads: {"CRM-LEAD-DEMO-0001": "New"}
    """
    require_manager()
    values = parse(leads)
    if not isinstance(values, dict) or not 1 <= len(values) <= PAGE_SIZE or not all(isinstance(value, str) for value in values.values()):
        frappe.throw("Select between 1 and 50 leads and their current stages.")
    for name in sorted(values):
        change_stage(require_lead(name, write=True, for_update=True), stage, values[name], lost_reason)
    return {"updated": len(values)}


@frappe.whitelist(methods=["POST"])
def save_profile(name, details):
    doc = require_lead(name, write=True, for_update=True)
    details = parse(details)
    if not isinstance(details, dict) or not details.keys() <= PROFILE_FIELDS.keys():
        frappe.throw("Choose valid applicant fields.")
    for field, value in details.items():
        if field == "uc_scholarship_interest":
            doc.set(field, int(bool(cint(value))))
        else:
            text = checked_text(value, doc.meta.get_field(field).label, PROFILE_FIELDS[field],
                                required=field in ("uc_programme", "uc_cycle"))
            if field == "uc_guardian_phone" and text:
                try:
                    text = normalize_phone(text)
                except ValueError as err:
                    frappe.throw(str(err))
            doc.set(field, text)
    doc.save()
    audit("Applicant details updated", lead=name, target=name)
    return {"name": name}


def possible_duplicates(name, phone, email, first_name, programme, intake):
    matches = [["mobile_no", "=", phone]] if phone else []
    if email:
        matches.append(["email", "=", email])
    candidates = {}
    filters = {"name": ["!=", name]} if name else {}
    fields = ["name", "lead_name", "uc_programme", "uc_cycle"]
    if matches:
        for row in frappe.get_list("CRM Lead", filters=filters, or_filters=matches, fields=fields, limit_page_length=20):
            candidates[row.name] = {**row, "reason": "Matching phone or email"}
    if first_name and programme and intake:
        for row in frappe.get_list("CRM Lead", filters={**filters, "first_name": first_name,
                                    "uc_programme": programme, "uc_cycle": intake}, fields=fields, limit_page_length=20):
            candidates.setdefault(row.name, {**row, "reason": "Matching first name, programme and intake"})
    return list(candidates.values())[:20]


@frappe.whitelist()
def duplicates(name):
    doc = require_lead(name)
    return possible_duplicates(name, doc.mobile_no, doc.email, doc.first_name, doc.uc_programme, doc.uc_cycle)


@frappe.whitelist(methods=["POST"])
def record_duplicate_review(name, other, outcome):
    require_manager()
    require_lead(name, write=True)
    if other not in {row["name"] for row in duplicates(name)}:
        frappe.throw("Choose a current duplicate candidate.")
    if outcome not in ("Separate applicants", "Duplicate enquiry"):
        frappe.throw("Choose a review outcome.")
    audit("Duplicate reviewed", lead=name, target=other, reason=outcome)
    return {"reviewed": True}


@frappe.whitelist()
def saved_views():
    require_staff()
    return parse(get_user_default(SAVED_KEY)) or []


@frappe.whitelist(methods=["POST"])
def save_view(label, filters, columns, mode):
    label = checked_text(label, "View name", 60)
    filters, columns = parse(filters), parse(columns)
    if not isinstance(filters, dict) or not filters.keys() <= {*FILTER_FIELDS, "search", "view", "sort", "start", "end"}:
        frappe.throw("Choose valid lead filters.")
    rules(filters)
    if (filters.get("view") or "all") not in VIEWS or (filters.get("sort") or "updated") not in ORDERS:
        frappe.throw("Choose a valid lead view or sort order.")
    if not isinstance(columns, list) or not all(value in COLUMNS for value in columns) or mode not in ("table", "board"):
        frappe.throw("Choose valid columns and layout.")
    views = [row for row in saved_views() if row["label"] != label]
    if len(views) >= 20:
        frappe.throw("Remove a saved view before adding another.")
    views.append({"label": label, "filters": filters, "columns": list(dict.fromkeys(columns)), "mode": mode})
    set_user_default(SAVED_KEY, frappe.as_json(views))
    return views


@frappe.whitelist(methods=["POST"])
def delete_view(label):
    views = [row for row in saved_views() if row["label"] != label]
    set_user_default(SAVED_KEY, frappe.as_json(views))
    return views


@frappe.whitelist()
def export_csv(**options):
    """Export accessible leads to CSV using the lead workspace filters.

    :option search: Search text to narrow the export.
    :example search: "Asha"
    :option programme: Admissions programme filter.
    :option stage: Admissions stage filter.
    :sample: {"search": "Asha"}
    """
    require_manager()
    if not frappe.has_permission("CRM Lead", "export"):
        frappe.throw("You do not have lead export permission.", frappe.PermissionError)
    rows, _ = results(options, 0, 5001)
    if len(rows) > 5000:
        frappe.throw("Narrow the filters to export 5,000 leads or fewer.")
    fields = ("name", "lead_name", "uc_stage", "uc_programme", "uc_cycle", "uc_source_label", "uc_campus", "assigned_name")
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(fields)
    for row in rows:
        cells = [str(row.get(field) or "") for field in fields]
        writer.writerow([("'" + value) if value.lstrip().startswith(("=", "+", "-", "@")) else value for value in cells])
    return output.getvalue()


@frappe.whitelist(methods=["POST"])
def import_csv(content, confirmed=0):
    r"""Preview or import a CSV of enquiries.

    :param content: CSV text with a header row. first_name, programme, and phone are required columns.
    :example content: "first_name,programme,phone\nAsha,B.Tech Computer Science,+12025550123\n"
    """
    require_manager()
    if not isinstance(content, str) or not 0 < len(content) <= 100000:
        frappe.throw("Choose a CSV file smaller than 100 KB.")
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")), strict=True)
    try:
        header = reader.fieldnames or []
        if not {"first_name", "programme", "phone"} <= set(header) or not set(header) <= set(CSV_FIELDS) or len(header) != len(set(header)):
            frappe.throw("Use first_name, programme and phone headers, plus optional last_name, email, city, cycle and source.")
        rows = list(reader)
    except csv.Error:
        frappe.throw("The CSV contains invalid quoting.")
    if not 1 <= len(rows) <= 100 or any(None in row or None in row.values() for row in rows):
        frappe.throw("Use 1 to 100 leads and supply a cell for every header.")
    preview = []
    imported = 0
    batch = fingerprint({"user": frappe.session.user, "csv": rows})
    for index, row in enumerate(rows):
        row = {key: value.strip() for key, value in row.items() if value.strip()}
        try:
            row["phone"] = normalize_phone(row.get("phone"))
        except ValueError as err:
            frappe.throw(f"CSV row {index + 2}: {err}")
        first_name = checked_text(row.get("first_name"), f"First name on row {index + 2}", 80)
        programme = checked_text(row.get("programme"), f"Programme on row {index + 2}", 120)
        candidates = possible_duplicates(None, row["phone"], row.get("email"), first_name, programme, row.get("cycle") or "2027–28")
        preview.append({"row": index + 2, "name": first_name, "duplicates": len(candidates)})
        if cint(confirmed):
            result = create_lead(**row, source_key=f"csv-{batch}-{index}")
            imported += int(not result["existing"])
    return {"rows": preview, "imported": imported}
