"""Campaigns bind approved configuration to a durable, consent-checked audience."""
from datetime import date
import json
from string import Formatter
import uuid

import frappe
from frappe.utils import get_datetime, now_datetime

from university_communications.api import checked_text, lock, parse, queue_intent
from university_communications.domain import fingerprint, render_template, sms_segments
from university_communications.notifications import invalidate, managers, notify
from university_communications.permissions import is_manager, require_lead, require_manager
from university_communications.policy import audit, eligibility, endpoint_for, template_fingerprint


CHANNELS = ("WhatsApp", "SMS")
MAX_RECIPIENTS = 200
MAX_CANDIDATES = 1000
AUDIENCE_FIELDS = {"programme": "uc_programme", "intake": "uc_cycle", "stage": "uc_stage",
                   "enquiry_source": "uc_source_label", "location": "uc_city", "counsellor": "lead_owner"}
AUDIENCE_DATES = ("last_contact_from", "last_contact_through")
RECIPIENT_FIELDS = ("lead", "endpoint", "eligibility_state", "decision_reason", "endpoint_fingerprint",
                    "rendered_message", "sms_segments")
CAMPAIGN_FIELDS = ["name", "title", "purpose", "channel", "template", "state", "eligible_count", "excluded_count",
                   "created_by", "prepared_by", "approved_by", "approved_at", "scheduled_at", "review_requested_at",
                   "queued_at", "completed_at", "review_reason", "creation"]
DELIVERY_STATES = ("Queued", "Dispatching", "Accepted", "Sent", "Delivered", "Read", "Failed", "Unknown",
                   "Excluded", "Cancelled")
ACTIVE_DELIVERY_STATES = {"Queued", "Dispatching", "Accepted", "Sent"}
SIMULATED_COST = {"WhatsApp": 40, "SMS": 25}  # Fictional unit rates in paise.


def _read_campaign(name, *, for_update=False):
    return frappe.get_doc("UC Campaign", name, for_update=for_update)


def _audience_filters(value):
    value = parse(value)
    if not isinstance(value, dict) or value.keys() - {*AUDIENCE_FIELDS, *AUDIENCE_DATES, "consent_eligibility"}:
        frappe.throw("Choose valid campaign audience filters.")
    filters = {}
    for field, raw in value.items():
        if not isinstance(raw, str):
            frappe.throw("Choose one value per campaign audience filter.")
        text = checked_text(raw, field.replace("_", " ").capitalize(), 140, required=False)
        if text:
            filters[field] = text
    for field in AUDIENCE_DATES:
        if field in filters:
            try:
                filters[field] = date.fromisoformat(filters[field]).isoformat()
            except ValueError:
                frappe.throw("Choose a valid last contact date.")
    if all(key in filters for key in AUDIENCE_DATES) and filters[AUDIENCE_DATES[0]] > filters[AUDIENCE_DATES[1]]:
        frappe.throw("The last contact start date must precede the end date.")
    if filters.get("consent_eligibility", "all") not in {"all", "eligible", "ineligible"}:
        frappe.throw("Choose a valid consent eligibility filter.")
    return filters


def _last_contact(leads):
    if not leads:
        return {}
    return dict(frappe.db.sql("""
        select lead, date(max(contacted_at))
          from (
            select lead, max(occurred_at) as contacted_at
              from `tabUC Provider Event`
             where lead in %(leads)s and processing_state='Processed'
               and (event_type='Incoming' or normalized_status in ('Delivered', 'Read', 'In Progress', 'Completed'))
             group by lead
            union all
            select lead, max(creation)
              from `tabUC Outbox`
             where lead in %(leads)s and state in ('Delivered', 'Read', 'In Progress', 'Completed')
             group by lead
            union all
            select reference_docname, max(start_time)
              from `tabCRM Call Log`
             where reference_doctype='CRM Lead' and reference_docname in %(leads)s
               and status='Completed'
             group by reference_docname
          ) contacts
         group by lead
    """, {"leads": leads}))


def _targeted_leads(filters):
    conditions = {column: filters[key] for key, column in AUDIENCE_FIELDS.items() if key in filters}
    leads = frappe.get_list("CRM Lead", filters=conditions, pluck="name", order_by="name asc",
                           limit_page_length=MAX_CANDIDATES + 1)
    if len(leads) > MAX_CANDIDATES:
        frappe.throw(f"Narrow the filters to at most {MAX_CANDIDATES} candidate leads.")
    if any(field in filters for field in AUDIENCE_DATES):
        contacts = _last_contact(leads)
        earliest = date.fromisoformat(filters["last_contact_from"]) if "last_contact_from" in filters else date.min
        latest = date.fromisoformat(filters["last_contact_through"]) if "last_contact_through" in filters else date.max
        leads = [lead for lead in leads if lead in contacts and earliest <= contacts[lead] <= latest]
    return leads


def _template_snapshot(template):
    return {key: template.get(key) for key in ("title", "body", "channel", "header_text", "footer_text",
                                              "quick_reply_buttons", "template_revision_key", "category")} | {
        "fingerprint": template_fingerprint(template),
    }


def _endpoint_fingerprint(endpoint):
    return fingerprint({key: endpoint.get(key) for key in ("name", "lead", "channel", "provider_account",
                                                             "identity_type", "external_identity", "phone_e164")})


def _render(template, lead):
    try:
        fields = {name for _, name, _, _ in Formatter().parse(template.body) if name is not None}
        values = {"first_name": lead.first_name, "programme": lead.uc_programme}
        return render_template(template.body, {key: values.get(key) for key in fields}), None
    except (TypeError, ValueError):
        return None, "The approved message could not be personalized for this lead."


def _recipient_rows(name):
    return frappe.get_all("UC Campaign Recipient", filters={"campaign": name},
                          fields=["name", *RECIPIENT_FIELDS, "outbox", "execution_reason"], order_by="lead asc")


def _snapshot(doc, rows):
    return fingerprint({
        "campaign": doc.name, "title": doc.title, "purpose": doc.purpose, "channel": doc.channel,
        "template": doc.template, "template_version": parse(doc.snapshot_template),
        "leads": parse(doc.audience_json), "filters": parse(doc.audience_filters),
        "scheduled_at": str(doc.scheduled_at) if doc.scheduled_at else None,
        "author": doc.created_by, "prepared_by": doc.prepared_by,
        "recipients": [{**{key: row.get(key) or None for key in RECIPIENT_FIELDS}, "sms_segments": row.get("sms_segments") or 0}
                       for row in rows],
    })


def _cost(channel, rows):
    eligible = [row for row in rows if row.get("eligibility_state") == "Eligible"]
    units = sum(row.get("sms_segments") or 0 for row in eligible) if channel == "SMS" else len(eligible)
    unit_price = SIMULATED_COST.get(channel, 0)
    return {"units": units, "amount": units * unit_price / 100, "unit_price": unit_price / 100, "currency": "INR"}


def _validate_snapshot(doc, rows, tpl):
    if (not doc.snapshot_template or _snapshot(doc, rows) != doc.audience_snapshot_hash
            or _template_snapshot(tpl) != parse(doc.snapshot_template) or tpl.approval_status != "Approved"):
        frappe.throw("The campaign configuration, recipients or template changed. Generate a new preview.")


def _reviewer(doc):
    if frappe.session.user in {doc.created_by, doc.prepared_by}:
        frappe.throw("A different admissions manager must review this campaign.")


def _record_campaign_event(action, name, reason=""):
    audit(action, target=name, reason=reason)
    invalidate(managers(), "campaigns")


@frappe.whitelist()
def list_campaigns():
    require_manager()
    rows = frappe.get_list("UC Campaign", fields=CAMPAIGN_FIELDS, order_by="creation desc, name desc",
                           limit_page_length=100)
    for row in rows:
        if not row.channel:
            row.channel = frappe.db.get_value("UC Template", row.template, "channel")
    return rows


@frappe.whitelist()
def audience_options():
    require_manager()
    values = {
        key: frappe.get_list("CRM Lead", filters={field: ["is", "set"]}, pluck=field, group_by=field,
                            order_by=f"{field} asc", limit_page_length=1000)
        for key, field in AUDIENCE_FIELDS.items()
    }
    owners = values["counsellor"]
    values["counsellor"] = (frappe.get_all("User", filters={"name": ["in", owners]}, fields=["name", "full_name"],
                                          order_by="full_name asc, name asc") if owners else [])
    return values


@frappe.whitelist(methods=["POST"])
def save_campaign(title, template, leads=None, name=None, purpose=None, channel=None, filters=None, scheduled_at=None):
    """Create or update a campaign draft.

    :param leads: Fixed audience of CRM Lead IDs. Supply this or filters.
    :param filters: Object defining the audience when leads is omitted.
    :param name: Campaign record ID when editing. Omit to create a new draft.
    :sample: {"title": "Application deadline reminder", "leads": ["CRM-LEAD-DEMO-0001"], "channel": "WhatsApp"}
    """
    require_manager()
    title = checked_text(title, "Campaign title", 140)
    tpl = frappe.get_doc("UC Template", template)
    if tpl.channel not in CHANNELS or (channel and channel != tpl.channel):
        frappe.throw("Choose a template for the selected WhatsApp or SMS channel.")
    filters = _audience_filters(filters) if filters is not None else None
    leads = parse(leads)
    if filters is not None and leads:
        frappe.throw("Choose either audience filters or a fixed lead list.")
    if filters is None:
        if (not isinstance(leads, list) or not leads or len(leads) > MAX_RECIPIENTS
                or any(not isinstance(lead, str) or not lead for lead in leads)):
            frappe.throw(f"Select between 1 and {MAX_RECIPIENTS} leads.")
        leads = sorted(set(leads))
        for lead in leads:
            require_lead(lead)
    if scheduled_at:
        try:
            scheduled_at = get_datetime(scheduled_at)
            if not scheduled_at or scheduled_at.tzinfo is not None or scheduled_at <= now_datetime():
                raise ValueError
        except (TypeError, ValueError):
            frappe.throw("Choose a future send time in the site timezone.")
    doc = _read_campaign(name, for_update=True) if name else frappe.get_doc({
        "doctype": "UC Campaign", "campaign_key": str(uuid.uuid4()), "created_by": frappe.session.user,
    })
    if doc.state in {"Queued", "Stopped"}:
        frappe.throw("Create a new draft to change a dispatched campaign.")
    doc.update({"title": title, "purpose": checked_text(purpose or tpl.purpose, "Purpose", 500), "template": template,
                "channel": tpl.channel, "scheduled_at": scheduled_at or None, "audience_json": json.dumps(leads or []),
                "audience_filters": json.dumps(filters) if filters is not None else None, "state": "Draft",
                "prepared_by": frappe.session.user, "approved_by": None, "approved_at": None, "review_requested_at": None,
                "snapshot_template": None, "audience_snapshot_hash": None, "template_hash": None,
                "eligible_count": 0, "excluded_count": 0, "review_reason": None})
    doc.save(ignore_permissions=True)
    if name:
        frappe.db.delete("UC Campaign Recipient", {"campaign": name})
    _record_campaign_event("Campaign draft updated" if name else "Campaign draft created", doc.name)
    return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def preview_campaign(name):
    require_manager()
    doc = _read_campaign(name, for_update=True)
    if doc.state in {"Queued", "Stopped"}:
        frappe.throw("This campaign has already been dispatched.")
    tpl = frappe.get_doc("UC Template", doc.template, for_update=True)
    if tpl.channel not in CHANNELS or (doc.channel and tpl.channel != doc.channel) or tpl.approval_status != "Approved":
        frappe.throw("Choose an approved template for the campaign channel.")
    filters = parse(doc.audience_filters)
    leads = _targeted_leads(filters) if filters is not None else parse(doc.audience_json)
    consent_filter = (filters or {}).get("consent_eligibility")
    preview = []
    recipients = set()
    for lead in leads:
        lead_doc = require_lead(lead)
        endpoint = endpoint_for(lead, tpl.channel)
        error = eligibility(endpoint, actor=frappe.session.user, template=tpl) if endpoint else "No verified recipient."
        if (consent_filter == "eligible" and error) or (consent_filter == "ineligible" and not error):
            continue
        endpoint_doc = frappe.get_doc("UC Endpoint", endpoint) if endpoint else None
        content, render_error = _render(tpl, lead_doc) if not error else (None, None)
        error = error or render_error
        if not error:
            identity = (endpoint_doc.provider_account, endpoint_doc.phone_e164 or endpoint_doc.external_identity)
            if identity in recipients:
                error = "Another selected lead has the same verified recipient."
            else:
                recipients.add(identity)
        preview.append({"lead": lead, "lead_name": lead_doc.lead_name, "endpoint": endpoint,
                        "eligibility_state": "Suppressed" if error else "Eligible",
                        "decision_reason": error or "Eligible for simulation",
                        "endpoint_fingerprint": _endpoint_fingerprint(endpoint_doc) if endpoint_doc else None,
                        "rendered_message": content if not error else None,
                        "sms_segments": sms_segments(content)["segments"] if content and not error and tpl.channel == "SMS" else 0})
        if len(preview) > MAX_RECIPIENTS:
            frappe.throw(f"Narrow the audience filters to at most {MAX_RECIPIENTS} recipients.")
    doc.channel = tpl.channel
    doc.template_hash = template_fingerprint(tpl)
    doc.snapshot_template = json.dumps(_template_snapshot(tpl))
    doc.audience_snapshot_hash = _snapshot(doc, preview)
    doc.eligible_count = sum(row["eligibility_state"] == "Eligible" for row in preview)
    doc.excluded_count = len(preview) - doc.eligible_count
    doc.update({"state": "Preview", "approved_by": None, "approved_at": None, "review_requested_at": None, "review_reason": None})
    doc.save(ignore_permissions=True)
    frappe.db.delete("UC Campaign Recipient", {"campaign": name})
    for row in preview:
        frappe.get_doc({"doctype": "UC Campaign Recipient", "recipient_key": fingerprint({"campaign": name, "lead": row["lead"]}),
                        "campaign": name, **{key: row[key] for key in RECIPIENT_FIELDS}}).insert(ignore_permissions=True)
    _record_campaign_event("Campaign preview generated", name, doc.audience_snapshot_hash)
    items = [{key: value for key, value in row.items() if key != "endpoint_fingerprint"} for row in preview]
    return {"name": name, "items": items, "eligible_count": doc.eligible_count, "excluded_count": doc.excluded_count,
            "body": tpl.body, "snapshot_hash": doc.audience_snapshot_hash, "cost": _cost(tpl.channel, preview)}


@frappe.whitelist(methods=["POST"])
def request_approval(name, snapshot_hash):
    require_manager()
    doc = _read_campaign(name, for_update=True)
    if doc.state != "Preview" or doc.audience_snapshot_hash != snapshot_hash or not doc.eligible_count:
        frappe.throw("Preview an eligible audience before requesting approval.")
    _validate_snapshot(doc, _recipient_rows(name), frappe.get_doc("UC Template", doc.template, for_update=True))
    if not doc.review_requested_at:
        doc.review_requested_at = now_datetime()
        doc.save(ignore_permissions=True)
        notify("Campaign approval requested", "UC Campaign", name, managers() - {doc.created_by, doc.prepared_by},
               source=snapshot_hash)
        _record_campaign_event("Campaign approval requested", name)
    return {"name": name, "state": doc.state}


@frappe.whitelist(methods=["POST"])
def approve_campaign(name, snapshot_hash):
    require_manager()
    doc = _read_campaign(name, for_update=True)
    _reviewer(doc)
    if doc.state != "Preview" or doc.audience_snapshot_hash != snapshot_hash or not doc.eligible_count:
        frappe.throw("Preview the current audience before approving this campaign.")
    _validate_snapshot(doc, _recipient_rows(name), frappe.get_doc("UC Template", doc.template, for_update=True))
    doc.update({"state": "Approved", "approved_by": frappe.session.user, "approved_at": now_datetime()})
    doc.save(ignore_permissions=True)
    _record_campaign_event("Campaign approved", name, snapshot_hash)
    return {"name": name, "state": "Approved"}


@frappe.whitelist(methods=["POST"])
def reject_campaign(name, snapshot_hash, reason):
    require_manager()
    doc = _read_campaign(name, for_update=True)
    _reviewer(doc)
    if doc.state != "Preview" or doc.audience_snapshot_hash != snapshot_hash:
        frappe.throw("Open the current preview before returning this campaign.")
    reason = checked_text(reason, "Rejection reason", 500)
    doc.update({"state": "Rejected", "review_reason": reason})
    doc.save(ignore_permissions=True)
    _record_campaign_event("Campaign rejected", name, reason)
    return {"name": name, "state": doc.state}


def _queue_campaign(doc, tpl, rows):
    eligible = [row for row in rows if row.eligibility_state == "Eligible"]
    leads = {}
    for row in eligible:
        try:
            leads[row.lead] = require_lead(row.lead, for_update=True)
        except (frappe.PermissionError, frappe.DoesNotExistError):
            leads[row.lead] = None
    for row in sorted(eligible, key=lambda row: row.endpoint):
        endpoint = frappe.get_doc("UC Endpoint", row.endpoint, for_update=True)
        lead = leads[row.lead]
        error = ("The campaign recipient changed after the preview." if (
            not lead or endpoint.mapping_status != "Verified" or endpoint_for(row.lead, tpl.channel) != row.endpoint
            or _endpoint_fingerprint(endpoint) != row.endpoint_fingerprint
        ) else eligibility(row.endpoint, actor=frappe.session.user, template=tpl))
        suppression_key = fingerprint({"endpoint": row.endpoint, "purpose": "Admissions updates"})
        if not error and frappe.db.get_value("UC Suppression", {"scope_key": suppression_key}, "active", for_update=True):
            error = "Contact is paused: this recipient has opted out."
        if not error and _render(tpl, lead)[0] != row.rendered_message:
            error = "Personalized content changed after the preview. Create a new campaign to contact this lead."
        if error:
            frappe.db.set_value("UC Campaign Recipient", row.name, "execution_reason", error)
            continue
        result = queue_intent(row.lead, tpl.channel, "campaign:" + row.name, template=tpl.name, campaign=doc.name,
                              expected_endpoint=row.endpoint)
        if result["content"] != row.rendered_message:
            frappe.throw("Personalized content changed during queueing. Generate a new preview.")
        frappe.db.set_value("UC Campaign Recipient", row.name, "outbox", result["name"])
    doc.update({"state": "Queued", "queued_at": now_datetime()})
    doc.save(ignore_permissions=True)
    _record_campaign_event("Campaign queued", doc.name)
    return {"name": doc.name, "state": doc.state}


@frappe.whitelist(methods=["POST"])
def dispatch_campaign(name):
    require_manager()
    doc = _read_campaign(name, for_update=True)
    if doc.state == "Queued":
        return {"name": name, "state": "Queued"}
    if (doc.state != "Approved" or not doc.approved_at or not doc.approved_by
            or doc.approved_by in {doc.created_by, doc.prepared_by}):
        frappe.throw("This campaign requires approval before dispatch.")
    if doc.scheduled_at and get_datetime(doc.scheduled_at) > now_datetime():
        frappe.throw("The approved send time has not arrived.")
    tpl = frappe.get_doc("UC Template", doc.template, for_update=True)
    rows = _recipient_rows(name)
    _validate_snapshot(doc, rows, tpl)
    return _queue_campaign(doc, tpl, rows)


@frappe.whitelist(methods=["POST"])
def stop_campaign(name):
    require_manager()
    doc = _read_campaign(name, for_update=True)
    if doc.state != "Stopped":
        doc.state = "Stopped"
        doc.save(ignore_permissions=True)
        frappe.db.sql("""update `tabUC Outbox` set state='Cancelled', reason='Campaign stopped before dispatch', modified=%s
                         where campaign=%s and state='Queued'""", (now_datetime(), name))
        _record_campaign_event("Campaign stopped", name)
    return {"name": name, "state": "Stopped"}


def delivery_error(intent, template):
    """Check both the approved content and recipient at the simulator handoff."""
    doc = frappe.db.get_value("UC Campaign", intent.campaign, ["state", "snapshot_template"], as_dict=True)
    if not doc or doc.state != "Queued":
        return "This campaign is no longer active."
    if not doc.snapshot_template:
        return None  # Existing, already-queued Day 1 intents keep their original policy.
    if (not template or _template_snapshot(template) != parse(doc.snapshot_template) or intent.operation != "Template"
            or intent.channel != template.channel or intent.provider_account != template.provider_account):
        return "The approved campaign template changed before dispatch."
    row = frappe.db.get_value("UC Campaign Recipient", {"campaign": intent.campaign, "outbox": intent.name},
                              ["lead", "endpoint", "endpoint_fingerprint", "rendered_message"], as_dict=True)
    if (not row or row.lead != intent.lead or row.endpoint != intent.endpoint or row.rendered_message != intent.content
            or row.endpoint_fingerprint != _endpoint_fingerprint(frappe.get_doc("UC Endpoint", intent.endpoint))):
        return "The approved campaign recipient or message changed before dispatch."
    try:
        variables = parse(intent.variables_json) or {}
        if not isinstance(variables, dict) or render_template(template.body, variables) != row.rendered_message:
            return "Personalized campaign values changed before dispatch."
    except (TypeError, ValueError):
        return "Personalized campaign values are invalid."
    return None


def run_scheduled(name):
    doc = _read_campaign(name, for_update=True)
    if doc.state != "Approved" or not doc.scheduled_at or get_datetime(doc.scheduled_at) > now_datetime():
        return
    actor = frappe.session.user
    try:
        tpl = frappe.get_doc("UC Template", doc.template, for_update=True)
        rows = _recipient_rows(name)
        try:
            if (not doc.approved_at or not doc.approved_by or doc.approved_by in {doc.created_by, doc.prepared_by}
                    or not is_manager(doc.approved_by) or not frappe.db.get_value("User", doc.approved_by, "enabled")):
                frappe.throw("The approving manager no longer has access.")
            _validate_snapshot(doc, rows, tpl)
        except frappe.ValidationError as exc:
            doc.update({"state": "Draft", "approved_by": None, "approved_at": None, "review_reason": str(exc)})
            doc.save(ignore_permissions=True)
            _record_campaign_event("Campaign schedule blocked", name, str(exc))
            return
        frappe.set_user(doc.approved_by)
        return _queue_campaign(doc, tpl, rows)
    finally:
        frappe.set_user(actor)


def sweep_scheduled():
    due = frappe.get_all("UC Campaign", filters={"state": "Approved", "scheduled_at": ["<=", now_datetime()]},
                         pluck="name", order_by="scheduled_at asc, name asc", limit=50)
    for name in due:
        frappe.enqueue("university_communications.campaigns.run_scheduled", name=name, queue="short", enqueue_after_commit=True)
    finished = frappe.db.sql("""
        select c.name
          from `tabUC Campaign` c
         where c.state in ('Queued', 'Stopped') and c.queued_at is not null and c.completed_at is null
           and not exists (
             select 1 from `tabUC Outbox` o where o.campaign=c.name and o.state in %(active)s
           )
         order by c.queued_at asc, c.name asc limit 50
    """, {"active": tuple(sorted(ACTIVE_DELIVERY_STATES))}, pluck=True)
    for name in finished:
        doc = _read_campaign(name, for_update=True)
        if not doc.completed_at:
            doc.db_set("completed_at", now_datetime())
            _record_campaign_event("Campaign completed", name)
            notify("Campaign completed", "UC Campaign", name, [doc.created_by], source="completed")


@frappe.whitelist()
def get_campaign(name):
    require_manager()
    doc = _read_campaign(name)
    rows = frappe.db.sql("""
        select r.name, r.lead, l.lead_name, r.eligibility_state, r.decision_reason, r.rendered_message,
               r.execution_reason, r.sms_segments, o.state as delivery_state, o.reason as delivery_reason,
               o.creation as queued_at, o.modified as delivery_updated_at
          from `tabUC Campaign Recipient` r
          left join `tabCRM Lead` l on l.name=r.lead
          left join `tabUC Outbox` o on o.name=r.outbox and o.campaign=r.campaign
         where r.campaign=%s order by r.lead asc
    """, name, as_dict=True)
    template = parse(doc.snapshot_template) or _template_snapshot(frappe.get_doc("UC Template", doc.template))
    channel = doc.channel or template["channel"]
    counts = dict.fromkeys((state for state in DELIVERY_STATES if channel == "WhatsApp" or state != "Read"), 0)
    for row in rows:
        if row.delivery_state == "Suppressed" or row.execution_reason or row.eligibility_state != "Eligible":
            row.delivery_state = "Excluded"
        if row.delivery_state in counts:
            counts[row.delivery_state] += 1
    return {
        "campaign": {**{key: doc.get(key) for key in CAMPAIGN_FIELDS}, "channel": channel},
        "items": rows, "snapshot_hash": doc.audience_snapshot_hash, "template": template,
        "audience_filters": parse(doc.audience_filters), "audience_leads": parse(doc.audience_json) or [],
        "cost": _cost(channel, rows),
        "delivery": {"counts": counts, "active": sum(counts[state] for state in ACTIVE_DELIVERY_STATES)},
        "history": frappe.get_all("UC Access Audit", filters={"target_name": name, "action": ["like", "Campaign %"]},
                                  fields=["actor", "action", "occurred_at", "reason"],
                                  order_by="occurred_at desc, name desc", limit=100),
    }
