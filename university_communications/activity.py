"""Permission-filtered, deterministic applicant activity."""
from datetime import date, timedelta

import frappe
from frappe.utils import get_datetime

from university_communications.api import checked_text
from university_communications.permissions import is_manager, require_lead

TYPES = ("WhatsApp", "SMS", "Call", "Note", "Task", "Assignment", "Consent", "Stage", "Campaign", "Provider event")
PAGE_SIZE = 50


@frappe.whitelist()
def timeline(lead, kind="", actor="", start="", end="", before="", focus=""):
    """List the activity recorded for one admissions lead.

    :param kind: Filter to one activity type. Leave empty to see all activity.
    :choices kind: ["", "WhatsApp", "SMS", "Call", "Note", "Task", "Assignment", "Consent", "Stage", "Campaign", "Provider event"]
    :param before: Cursor from the previous timeline response. Leave empty to start at the newest entry.
    :param focus: Exact activity key to open from search. Leave empty to browse the timeline.
    :sample: {"kind": "Note"}
    """
    require_lead(lead)
    if kind and kind not in TYPES:
        frappe.throw("Choose an activity type.")
    actor = checked_text(actor, "Activity actor", 120, required=False)
    try:
        start_at = date.fromisoformat(start) if start else None
        last = date.fromisoformat(end) if end else None
        end_before = last + timedelta(days=1) if last else None
        if start_at and last and last < start_at:
            frappe.throw("Choose an end date on or after the start date.")
    except (ValueError, OverflowError):
        frappe.throw("Enter valid activity dates.")
    cursor_time, _, cursor_id = before.partition("|")
    parameters = {
        "lead": lead, "kind": kind, "actor": actor, "match_actor": f"%{actor}%",
        "start": start_at, "end": end_before, "cursor": get_datetime(cursor_time) if cursor_time else None,
        "key": cursor_id, "limit": PAGE_SIZE + 1, "manager": is_manager(),
        "focus": checked_text(focus, "Activity entry", 160, required=False),
        "crm_notes": bool(frappe.has_permission("FCRM Note", "read")),
    }
    items = frappe.db.sql("""
        select entries.*, coalesce(u.full_name, entries.actor_id, 'Applicant') as actor
        from (
            select concat('out-', o.name) as activity_key, o.creation as timestamp,
                   if(o.channel='Voice', 'Call', o.channel) as kind, o.requested_by as actor_id,
                   coalesce(log.uc_outcome, o.state) as outcome,
                   if(log.uc_call_comment is null, o.content, summary.content) as content, o.name as document,
                   o.channel as origin, log.name as call_log
            from `tabUC Outbox` o
            left join `tabCRM Call Log` log on log.name=o.crm_call_log
            left join `tabComment` summary on summary.name=log.uc_call_comment
            where o.lead=%(lead)s
            union all
            select concat('in-', event.name), event.creation, 'WhatsApp', null,
                   'Incoming', event.content, event.name, 'WhatsApp', null
            from `tabUC Provider Event` event
            where event.lead=%(lead)s and event.channel='WhatsApp' and event.event_type='Incoming'
            union all
            select concat('call-', log.name), coalesce(log.start_time, log.creation), 'Call',
                   coalesce(log.caller, log.receiver), coalesce(log.uc_outcome, log.status),
                   coalesce(summary.content, log.uc_route, concat(log.type, ' call')), log.name, 'Voice', log.name
            from `tabCRM Call Log` log
            left join `tabComment` summary on summary.name=log.uc_call_comment
            where log.reference_doctype='CRM Lead' and log.reference_docname=%(lead)s
                  and not exists (select 1 from `tabUC Outbox` o where o.lead=%(lead)s and o.crm_call_log=log.name)
            union all
            select concat('note-', note.name), note.creation, 'Note', note.owner,
                   'Added', note.content, note.name, 'Comment', null
            from `tabComment` note
            where note.reference_doctype='CRM Lead' and note.reference_name=%(lead)s and note.comment_type='Comment'
                  and (%(focus)s=concat('note-', note.name) or not exists (
                      select 1 from `tabCRM Call Log` log
                       where log.reference_docname=%(lead)s and log.uc_call_comment=note.name))
            union all
            select concat('crm-note-', n.name), n.creation, 'Note', n.owner, 'Added',
                   concat(n.title, '\n', coalesce(n.content,'')), n.name, 'FCRM Note', null
            from `tabFCRM Note` n where n.reference_doctype='CRM Lead' and n.reference_docname=%(lead)s
                   and %(focus)s!='' and %(crm_notes)s
            union all
            select concat('email-', c.name), c.creation, 'Email', c.owner, c.sent_or_received,
                   concat(coalesce(c.subject,''), '\n', coalesce(c.content,'')), c.name, 'Email', null
            from `tabCommunication` c where c.reference_doctype='CRM Lead' and c.reference_name=%(lead)s
                  and c.communication_medium='Email' and c.communication_type='Communication' and %(focus)s!=''
            union all
            select concat('todo-', task.name), task.creation, 'Task', task.owner,
                   'Scheduled', task.description, task.name, 'ToDo', null
            from `tabToDo` task
            where task.reference_type='CRM Lead' and task.reference_name=%(lead)s and task.uc_follow_up=1
            union all
            select concat('done-', task.name), task.uc_completed_at, 'Task', task.uc_completed_by,
                   'Completed', task.description, task.name, 'ToDo', null
            from `tabToDo` task
            where task.reference_type='CRM Lead' and task.reference_name=%(lead)s and task.uc_completed_at is not null
            union all
            select concat('audit-', audit.name), audit.occurred_at,
                   case audit.action when 'Lead assigned' then 'Assignment' when 'Stage changed' then 'Stage' else 'Consent' end,
                   audit.actor, audit.action,
                   case audit.action when 'Stage changed' then concat(coalesce(audit.before_value, '—'), ' → ', audit.after_value) else audit.reason end,
                   audit.target_name, coalesce(endpoint.channel, 'Audit'), null
            from `tabUC Access Audit` audit
            left join `tabUC Endpoint` endpoint on endpoint.name=audit.target_name and endpoint.lead=audit.lead
            where audit.lead=%(lead)s and audit.action in ('Lead assigned', 'Stage changed', 'Recipient verified', 'Recipient corrected')
            union all
            select concat('consent-', consent.name), consent.occurred_at, 'Consent', consent.recorded_by,
                   concat(consent.channel, ' · ', consent.action), consent.evidence, consent.name, consent.channel, null
            from `tabUC Consent Event` consent
            where consent.lead=%(lead)s
            union all
            select concat('event-', event.name), event.occurred_at, 'Provider event', null,
                     event.normalized_status, concat(event.channel,
                       if(event.event_type='Reconciliation', ' manager reconciliation', ' status receipt')),
                     event.outbox, event.channel, null
            from `tabUC Provider Event` event
            where event.lead=%(lead)s and event.event_type in ('Status', 'Reconciliation')
            union all
            select concat('campaign-', recipient.name), recipient.modified, 'Campaign', campaign.created_by,
                   recipient.eligibility_state, campaign.title, campaign.name, 'Campaign', null
            from `tabUC Campaign Recipient` recipient
            join `tabUC Campaign` campaign on campaign.name=recipient.campaign
            where %(manager)s and recipient.lead=%(lead)s
        ) entries
        left join `tabUser` u on entries.actor_id=u.name
        where (%(kind)s='' or entries.kind=%(kind)s)
          and (%(focus)s='' or entries.activity_key=%(focus)s)
          and (%(actor)s='' or coalesce(u.full_name, entries.actor_id,
                  case when entries.kind!='Provider event' then 'Applicant'
                       when entries.content like '%% manager reconciliation' then 'Admissions manager'
                       else 'Simulator' end) like %(match_actor)s
                  or entries.actor_id like %(match_actor)s)
          and (%(start)s is null or entries.timestamp >= %(start)s)
          and (%(end)s is null or entries.timestamp < %(end)s)
          and (%(cursor)s is null or entries.timestamp < %(cursor)s or (entries.timestamp=%(cursor)s and activity_key < %(key)s))
        order by entries.timestamp desc, activity_key desc
        limit %(limit)s
    """, parameters, as_dict=True)
    rows = items[:PAGE_SIZE]
    for row in rows:
        if row.kind == "Provider event":
            row.actor = "Admissions manager" if row.content.endswith("manager reconciliation") else "Simulator"
    cursor = f"{rows[-1].timestamp}|{rows[-1].activity_key}" if len(items) > PAGE_SIZE else None
    return {"items": rows, "before": cursor}


@frappe.whitelist()
def native_notifications():
    from crm.api.notifications import get_notifications

    return sorted(get_notifications(), key=lambda row: (row["creation"], row["hash"]), reverse=True)
