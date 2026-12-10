"""Summarize attributable admissions work and the current portfolio."""
from datetime import timedelta

import frappe
from frappe.utils import now_datetime

from university_communications.domain import INACTIVE_STAGES


# All SQL fragments are fixed below. Dates and staff identities are bound separately.
ACTIVITY_SOURCES = (
    ("requested_by", "o.creation", """
        o.lead, o.channel, o.state, if(o.campaign is null or o.campaign='', 0, 1),
        c.duration
    """, """
        `tabUC Outbox` o left join `tabCRM Call Log` c on c.name=o.crm_call_log
    """, "1=1"),
    ("receiver", "start_time", """
        reference_docname, 'Inbound call', status, 0, duration
    """, "`tabCRM Call Log`", "type='Incoming' and reference_doctype='CRM Lead'"),
    ("uc_completed_by", "uc_completed_at", """
        reference_name, 'Follow-up completed',
        case when uc_due_at_completion is null then 'No due time'
             when uc_completed_at <= uc_due_at_completion then 'On time' else 'Late' end,
        0, null
    """, "`tabToDo`", "reference_type='CRM Lead' and uc_follow_up=1 and status='Closed'"),
    ("owner", "creation", """
        reference_name, 'Follow-up scheduled', '', 0, null
    """, "`tabToDo`", "reference_type='CRM Lead' and uc_follow_up=1"),
    ("owner", "creation", """
        reference_name, 'Note', '', 0, null
    """, "`tabComment`", "reference_doctype='CRM Lead' and comment_type='Comment'"),
    ("owner", "creation", """
        name, 'Lead created', '', 0, null
    """, "`tabCRM Lead`", "1=1"),
    ("subject_user", "occurred_at", """
        lead, 'Lead received', '', 0, null
    """, "`tabUC Access Audit`", "action='Lead assigned'"),
    ("actor", "occurred_at", """
        lead, 'Stage changed', after_value, 0, null
    """, "`tabUC Access Audit`", "action='Stage changed'"),
    ("actor", "occurred_at", """
        lead, 'Call summary', reason, 0, null
    """, "`tabUC Access Audit`", "action='Call summary saved'"),
)

ACTIVITY_SQL = " union all ".join(
    f"""select {actor}, {occurred}, {columns} from {table}
        where {actor} in %(people)s and {occurred} >= %(start)s
          and {occurred} < %(stop)s and {condition}"""
    for actor, occurred, columns, table, condition in ACTIVITY_SOURCES
)
ACTIVITY_CTE = ("with activity(actor, occurred, lead, kind, state, campaign, seconds) as ("
                + ACTIVITY_SQL + ") ")

COUNTS = {
    "leads_created": "kind='Lead created'",
    "leads_received": "kind='Lead received'",
    "notes": "kind='Note'",
    "calls": "kind='Voice'",
    "connected": "kind='Voice' and state='Completed'",
    "call_answers_known": "kind='Voice' and state in ('Completed','Busy','No Answer')",
    "inbound": "kind='Inbound call'",
    "inbound_answered": "kind='Inbound call' and state='Completed'",
    "call_summaries": "kind='Call summary'",
    "messages": "kind in ('WhatsApp','SMS')",
    "delivered": "kind in ('WhatsApp','SMS') and state in ('Delivered','Read')",
    "campaign_messages": "campaign=1",
    "completed": "kind='Follow-up completed'",
    "scheduled": "kind='Follow-up scheduled'",
    "on_time": "kind='Follow-up completed' and state='On time'",
    "late": "kind='Follow-up completed' and state='Late'",
    "stage_moves": "kind='Stage changed'",
}
WORKED = "kind in ('Voice','Inbound call','WhatsApp','SMS','Note','Follow-up scheduled','Follow-up completed','Stage changed','Call summary')"
REACHED = "(kind in ('Voice','Inbound call') and state='Completed') or (kind in ('WhatsApp','SMS') and state in ('Delivered','Read'))"


def date_params(people, start, end):
    return {"people": tuple(people), "start": start, "stop": end + timedelta(days=1)}


def summaries(people, start, end):
    if not people:
        return {}
    counts = ", ".join(f"sum(case when {rule} then 1 else 0 end) as {key}" for key, rule in COUNTS.items())
    rows = frappe.db.sql(ACTIVITY_CTE + f""",
        handoffs as (
            select actor, lead, max(occurred) as assigned_at from activity
            where kind='Lead received' group by actor, lead
        ), outreach as (
            select h.actor, h.lead, h.assigned_at, min(a.occurred) as first_attempt
            from handoffs h join activity a on a.actor=h.actor and a.lead=h.lead
                and a.occurred >= h.assigned_at
            where a.kind in ('Voice','WhatsApp','SMS') and a.campaign=0
                and a.state not in ('Queued','Dispatching','Suppressed','Cancelled')
            group by h.actor, h.lead, h.assigned_at
        ), response_time as (
            select actor, count(*) as responses,
                round(avg(timestampdiff(minute, assigned_at, first_attempt))) as first_outreach_minutes
            from outreach group by actor
        ), totals as (
        select actor, {counts},
            count(distinct case when {WORKED} then lead end) as leads_worked,
            count(distinct case when {REACHED} then lead end) as leads_reached,
            count(distinct case when kind='Stage changed' and state='Application' then lead end) as applications,
            count(distinct case when kind='Stage changed' and state='Admitted' then lead end) as admissions,
            round(avg(case when kind in ('Voice','Inbound call') and state='Completed'
                then nullif(seconds, 0) end)) as average_seconds
        from activity group by actor
        )
        select totals.*, coalesce(response_time.responses, 0) as responses, response_time.first_outreach_minutes
        from totals left join response_time on response_time.actor=totals.actor
    """, date_params(people, start, end), as_dict=True)
    return {
        row.actor: {key: int(value) if value is not None else None for key, value in row.items() if key != "actor"}
        for row in rows
    }


def portfolios(people):
    if not people:
        return {}
    now = now_datetime()
    params = {"people": tuple(people), "closed": INACTIVE_STAGES, "now": now, "tomorrow": now.date() + timedelta(days=1)}
    lead_rows = frappe.db.sql("""
        select lead_owner, count(*) as assigned,
            sum(coalesce(uc_stage, '') not in %(closed)s) as active,
            sum(uc_priority='High' and coalesce(uc_stage, '') not in %(closed)s) as `high_priority`,
            sum(coalesce(uc_stage, '') in ('New','')) as new_leads
        from `tabCRM Lead` where lead_owner in %(people)s
        group by lead_owner
    """, params, as_dict=True)
    task_rows = frappe.db.sql("""
        select allocated_to, count(*) as open_followups,
            sum(uc_due_at is not null and uc_due_at < %(now)s) as overdue,
            sum(uc_due_at is not null and uc_due_at >= %(now)s and uc_due_at < %(tomorrow)s) as due_today,
            sum(uc_due_at is null) as unscheduled
        from `tabToDo`
        where allocated_to in %(people)s and reference_type='CRM Lead'
            and uc_follow_up=1 and status='Open'
        group by allocated_to
    """, params, as_dict=True)
    result = {user: dict.fromkeys(("assigned", "active", "high_priority", "new_leads", "open_followups", "overdue", "due_today", "unscheduled"), 0) for user in people}
    for rows, identity in ((lead_rows, "lead_owner"), (task_rows, "allocated_to")):
        for row in rows:
            result[row[identity]].update({key: int(value or 0) for key, value in row.items() if key != identity})
    return result


def details(person, start, end):
    params = date_params([person], start, end)
    breakdown = frappe.db.sql(ACTIVITY_CTE + """
        select kind, state, campaign, count(*) as count
        from activity group by kind, state, campaign order by kind, count desc, state
    """, params, as_dict=True)
    trend = frappe.db.sql(ACTIVITY_CTE + """
        select date(occurred) as day, sum(kind in ('Voice','Inbound call')) as calls,
            sum(kind in ('WhatsApp','SMS')) as messages, sum(kind='Follow-up completed') as followups,
            sum(kind='Stage changed') as stages
        from activity group by date(occurred) order by day
    """, params, as_dict=True)
    recent = frappe.db.sql(ACTIVITY_CTE + """
        select occurred, lead, kind, state, campaign from activity
        order by occurred desc, lead, kind limit 25
    """, params, as_dict=True)
    visible_leads = {row.name: row.lead_name for row in frappe.get_list(
        "CRM Lead", filters={"name": ["in", list({row.lead for row in recent if row.lead})]},
        fields=["name", "lead_name"], limit_page_length=25,
    )} if any(row.lead for row in recent) else {}
    for row in recent:
        row["lead_name"] = visible_leads.get(row.lead)
        if row.lead not in visible_leads:
            row["lead"] = None
    snapshot = {}
    for label, field in (("pipeline", "uc_stage"), ("programmes", "uc_programme"), ("sources", "uc_source_label")):
        snapshot[label] = frappe.db.sql(f"""
            select coalesce(nullif({field},''), 'Unspecified') as label, count(*) as count
            from `tabCRM Lead` where lead_owner=%s
            group by label order by count desc, label
        """, person, as_dict=True)
    return {"breakdown": breakdown, "trend": trend, "recent": recent, **snapshot}
