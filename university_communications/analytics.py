"""Admissions manager aggregates and matching, paginated record lists."""
from datetime import timedelta

import frappe
from frappe.utils import cint, get_system_timezone, now_datetime

from university_communications.api import checked_text
from university_communications.domain import STAGES
from university_communications.permissions import require_manager, visible_lead_select
from university_communications.performance import period, team


DIMENSIONS = {"programme": "uc_programme", "intake": "uc_cycle", "source": "uc_source_label"}
OPTIONAL_DIMENSIONS = {"campus": "uc_campus", "team": "uc_team"}
ADMISSIONS = {
    "total": "1=1", "new": "stage='New'", "assigned": "assigned_to is not null",
    "unassigned": "assigned_to is null", "contacted": "progress >= 1", "interested": "progress >= 2",
    "started": "progress >= 3", "submitted": "submitted=1", "admitted": "progress >= 4", "lost": "stage='Not interested'",
}
CHANNELS = ("Voice", "WhatsApp", "SMS")
ATTEMPTED = "state not in ('Queued','Dispatching','Suppressed','Cancelled')"
POSITIVE = "((channel='Voice' and state in ('Completed','In Progress')) or (channel<>'Voice' and state in ('Delivered','Read')))"
KNOWN = f"({POSITIVE} or (channel='Voice' and state in ('No Answer','Busy','Missed')) or (channel<>'Voice' and state='Failed'))"
FOLLOWUP_AGE = "case when hours_overdue < 24 then 'Under 24 hours' when hours_overdue < 72 then '1–2 days' when hours_overdue < 168 then '3–6 days' else '7+ days' end"
ACTIVE_LEAD = "coalesce(uc_stage,'') not in ('Admitted','Not interested')"
WORKLOAD = f"""{ACTIVE_LEAD} and exists (
    select 1 from `tabHas Role` r where r.parent=leads.lead_owner and r.parenttype='User' and r.role='Admissions Counsellor'
)"""


def _scope(start, end, programme, intake, counsellor, source, campus, team_filter, stage, channel):
    require_manager()
    first, last = period(start, end)
    params = {"start": first, "stop": last + timedelta(days=1), "now": now_datetime(),
              "counsellor": checked_text(counsellor, "Counsellor", 140, required=False),
              "stage": checked_text(stage, "Stage", 140, required=False),
              "channel": checked_text(channel, "Channel", 40, required=False)}
    if (params["stage"] and params["stage"] not in STAGES) or (params["channel"] and params["channel"] not in CHANNELS):
        frappe.throw("Choose a valid stage and communication channel.")
    filters = {"programme": programme, "intake": intake, "source": source, "campus": campus, "team": team_filter}
    fields = {**DIMENSIONS, **{key: field for key, field in OPTIONAL_DIMENSIONS.items()
                               if frappe.db.has_column("CRM Lead", field)}}
    for key in filters:
        params[key] = checked_text(filters[key], key.capitalize(), 140, required=False)
        if params[key] and key not in fields:
            frappe.throw(f"{key.capitalize()} is not configured for admissions.")

    # Compose Frappe's permission-filtered lead query so aggregate counts and lists share the same boundary.
    visible = visible_lead_select(["name", "lead_name", "lead_owner", "uc_stage", "creation", *fields.values()])
    conditions = [f"`{field}`=%({key})s" for key, field in fields.items() if params[key]]
    if params["stage"]:
        conditions.append("""coalesce(nullif(case when exists (
                select 1 from `tabUC Access Audit` a where a.lead=visible.name and a.action='Stage changed'
                    and a.occurred_at >= %(stop)s
            ) then (
                select a.before_value from `tabUC Access Audit` a where a.lead=visible.name and a.action='Stage changed'
                    and a.occurred_at >= %(stop)s order by a.occurred_at, a.creation, a.name limit 1
            ) else visible.uc_stage end,''), 'New')=%(stage)s""")
    base = f"with visible as ({visible}), leads as (select * from visible where {' and '.join(conditions) or '1=1'})"
    return base, fields, params, first, last


def _run(base, sql, params, extra=""):
    return frappe.db.sql(base + extra + " " + sql, params, as_dict=True)


def _counts(conditions):
    return ", ".join(f"count(case when {condition} then 1 end) as `{key}`" for key, condition in conditions.items())


def _rate(positive, known):
    return round(100 * positive / known, 1) if known else None


ADMISSIONS_DATA = """,
    created as (
        select * from leads where creation >= %(start)s and creation < %(stop)s
    ),
    later_changes as (
        select a.lead, a.action, a.before_value,
            row_number() over (partition by a.lead, a.action order by a.occurred_at, a.creation, a.name) as first_change
        from `tabUC Access Audit` a join created l on l.name=a.lead
        where a.action in ('Stage changed','Lead assigned') and a.occurred_at >= %(stop)s
    ),
    snapshot as (
        select l.*,
            coalesce(nullif(case when s.first_change is null then l.uc_stage else s.before_value end,''), 'New') as stage,
            nullif(case when o.first_change is null then l.lead_owner else o.before_value end,'') as assigned_to
        from created l
        left join later_changes s on s.lead=l.name and s.action='Stage changed' and s.first_change=1
        left join later_changes o on o.lead=l.name and o.action='Lead assigned' and o.first_change=1
        where %(counsellor)s='' or %(counsellor)s=case when o.first_change is null then l.lead_owner else o.before_value end
    ),
    stage_history as (
        select name as lead, stage from snapshot
        union all
        select a.lead, a.after_value from `tabUC Access Audit` a join snapshot l on l.name=a.lead
            where a.action='Stage changed' and a.occurred_at < %(stop)s
        union all
        select a.lead, a.before_value from `tabUC Access Audit` a join snapshot l on l.name=a.lead
            where a.action='Stage changed' and a.occurred_at < %(stop)s
    ),
    progress as (
        select lead,
            max(case stage when 'Admitted' then 4 when 'Application Submitted' then 3
                when 'Application' then 3 when 'Interested' then 2 when 'Contacted' then 1 else 0 end) as progress,
            max(stage='Application Submitted') as submitted
        from stage_history group by lead
    ),
    admissions as (
        select l.*, p.progress, p.submitted from snapshot l join progress p on p.lead=l.name
    )
"""

COMMUNICATION_DATA = f""",
    received_whatsapp as (
        select e.name, e.lead, e.occurred_at,
            row_number() over (partition by e.lead, e.provider_account, coalesce(nullif(e.provider_object_id,''),e.name)
                order by e.occurred_at, e.name) as first_receipt
        from `tabUC Provider Event` e join leads l on l.name=e.lead
        where e.channel='WhatsApp' and e.event_type='Incoming' and e.processing_state='Processed'
            and e.occurred_at < %(stop)s
    ),
    activity as (
        select o.name, o.lead, o.channel, o.state, o.requested_by as actor, coalesce(a.started_at,o.creation) as occurred,
            o.campaign, log.duration as seconds, 0 as incoming
        from `tabUC Outbox` o join leads l on l.name=o.lead
        left join `tabUC Dispatch Attempt` a on a.attempt_key=concat(o.name, ':1')
        left join `tabCRM Call Log` log on log.name=o.crm_call_log
        where coalesce(a.started_at,o.creation) >= %(start)s and coalesce(a.started_at,o.creation) < %(stop)s and {ATTEMPTED}
        union all
        select c.name, c.reference_docname, 'Voice', c.status, c.receiver,
            coalesce(c.start_time,c.creation), null, c.duration, 1
        from `tabCRM Call Log` c join leads l on l.name=c.reference_docname
        where c.type='Incoming' and c.reference_doctype='CRM Lead'
            and c.status<>'Queued'
            and coalesce(c.start_time,c.creation) >= %(start)s and coalesce(c.start_time,c.creation) < %(stop)s
        union all
        select e.name, e.lead, 'WhatsApp', 'Incoming', null, e.occurred_at, null, null, 1
        from received_whatsapp e where e.first_receipt=1 and e.occurred_at >= %(start)s
    ),
    communications as (
        select * from activity where (%(counsellor)s='' or actor=%(counsellor)s)
            and (%(channel)s='' or channel=%(channel)s)
    ),
    delivered_whatsapp as (
        select a.lead, min(coalesce(e.occurred_at, a.occurred)) as first_delivery
        from communications a left join `tabUC Provider Event` e on e.lead=a.lead and e.outbox=a.name
            and e.event_type='Status' and e.normalized_status in ('Delivered','Read') and e.processing_state='Processed'
        where a.channel='WhatsApp' and a.incoming=0 and a.state in ('Delivered','Read')
        group by a.lead having first_delivery < %(stop)s
    ),
    whatsapp_replies as (
        select w.lead, min(a.occurred) as occurred
        from delivered_whatsapp w join activity a on a.lead=w.lead and a.channel='WhatsApp'
            and a.incoming=1 and a.occurred >= w.first_delivery
        group by w.lead
    )
"""

RESPONSE_DATA = """,
    ownership_changes as (
        select a.lead, a.name, a.occurred_at, nullif(a.before_value,'') as before_owner,
            nullif(a.after_value,'') as actor,
            row_number() over(partition by a.lead order by a.occurred_at, a.creation, a.name) as first_change
        from `tabUC Access Audit` a join leads l on l.name=a.lead
        where a.action='Lead assigned'
    ),
    assignment_events as (
        select lead, name, occurred_at as assigned_at, actor from ownership_changes
        union all
        select l.name, '', l.creation,
            nullif(case when o.first_change=1 then o.before_owner else l.lead_owner end, '')
        from leads l left join ownership_changes o on o.lead=l.name and o.first_change=1
    ),
    assignments as (
        select *, lead(assigned_at) over (partition by lead order by assigned_at, name) as next_assignment
        from assignment_events
    ),
    response_times as (
        select a.lead, a.name, a.actor, a.assigned_at, min(o.occurred) as occurred,
            timestampdiff(second, a.assigned_at, min(o.occurred)) as elapsed_seconds
        from assignments a join communications o on o.lead=a.lead and o.actor=a.actor
            and o.incoming=0 and nullif(o.campaign,'') is null and o.occurred >= a.assigned_at
            and o.occurred < coalesce(a.next_assignment, %(stop)s)
        where a.assigned_at >= %(start)s and a.assigned_at < %(stop)s
        group by a.lead, a.name, a.actor, a.assigned_at
    )
"""

FOLLOWUP_DATA = """,
    followups as (
        select t.name, t.reference_name as lead, t.status, t.uc_completed_at as completed,
            case when t.status='Closed' then t.uc_completed_by else t.allocated_to end as actor,
            case when t.status='Closed' then t.uc_due_at_completion else t.uc_due_at end as due,
            timestampdiff(hour, t.uc_due_at, %(now)s) as hours_overdue
        from `tabToDo` t join leads l on l.name=t.reference_name
        where t.reference_type='CRM Lead' and t.uc_follow_up=1 and t.status in ('Open','Closed')
            and (%(counsellor)s='' or %(counsellor)s=case when t.status='Closed' then t.uc_completed_by else t.allocated_to end)
    ),
    due_followups as (
        select * from followups where due >= %(start)s and due < %(stop)s and due < %(now)s
            and (status='Open' or completed is not null)
    ),
    overdue_followups as (
        select *, {AGE} as age from followups where status='Open' and due < %(now)s
    )
""".format(AGE=FOLLOWUP_AGE)


@frappe.whitelist(methods=["GET"])
def dashboard(start=None, end=None, programme=None, intake=None, counsellor=None, source=None, campus=None, team=None,
              stage=None, channel=None):
    """Read the manager dashboard metrics for the chosen reporting period.

    :sample: {"start": "2026-11-01", "end": "2026-11-30"}
    """
    base, fields, params, first, last = _scope(start, end, programme, intake, counsellor, source, campus, team, stage, channel)
    admissions = _run(base, f"select {_counts(ADMISSIONS)} from admissions", params, ADMISSIONS_DATA)[0]
    admissions["conversion"] = _rate(admissions.admitted, admissions.total)
    options = _run(base, " union all ".join(
        f"select '{key}' as dimension, `{field}` as label from visible where nullif(`{field}`,'') is not null group by `{field}`"
        for key, field in fields.items()), params)
    filter_options = {key: sorted(row.label for row in options if row.dimension == key) for key in fields}
    people = _team()
    filter_options["counsellor"] = people
    breakdowns = _run(base, " union all ".join(
        f"select '{key}' as dimension, coalesce(`{column}`,'') as label, count(*) as count from admissions group by label"
        for key, column in {"stage": "stage", "programme": "uc_programme", "source": "uc_source_label"}.items()
    ) + " order by count desc, label", params, ADMISSIONS_DATA)
    lead_days = _run(base, "select date(creation) as day, count(*) as enquiries from admissions group by day", params, ADMISSIONS_DATA)
    activity = _run(base, f"""
        select channel, count(*) as events, {_counts({'positive': POSITIVE, 'known': KNOWN})},
            round(avg(case when channel='Voice' and state='Completed' then seconds end)) as average_seconds
        from communications where channel='Voice' or incoming=0 group by channel
    """, params, COMMUNICATION_DATA)
    by_channel = {row.channel: row for row in activity}
    channels = []
    for channel in CHANNELS:
        row = by_channel.get(channel, {})
        total, positive, known = (row.get(key, 0) for key in ("events", "positive", "known"))
        channels.append({"channel": channel, "events": total, "positive": positive, "known": known,
                         "unresolved": total - known, "rate": _rate(positive, known)})
    messaging = _run(base, """
        select (select count(*) from delivered_whatsapp) as delivered_leads,
            (select count(*) from whatsapp_replies) as replies,
            (select count(*) from communications where channel='Voice' and state in ('No Answer','Busy','Missed')) as missed,
            (select round(avg(elapsed_seconds)/60, 1) from response_times) as first_response
    """, params, COMMUNICATION_DATA + RESPONSE_DATA)[0]
    communication_days = _run(base, f"""
        select date(occurred) as day, {_counts({'calls': "channel='Voice'", 'whatsapp': "channel='WhatsApp'", 'sms': "channel='SMS'"})}
        from communications group by day
    """, params, COMMUNICATION_DATA)
    task_stats = _run(base, f"""
        select (select count(*) from due_followups) as due,
            (select count(*) from due_followups where completed <= due) as on_time,
            (select count(*) from overdue_followups) as overdue,
            (select count(*) from leads where {WORKLOAD}
                and (%(counsellor)s='' or lead_owner=%(counsellor)s)) as workload
    """, params, FOLLOWUP_DATA)[0]
    ageing = _run(base, "select age as label,count(*) as count from overdue_followups group by age", params, FOLLOWUP_DATA)
    return {
        "start": first, "end": last, "timezone": get_system_timezone(), "options": filter_options,
        "admissions": admissions, "breakdowns": breakdowns, "ageing": ageing,
        "trend": _daily(first, last, lead_days, communication_days),
        "operations": {
            "followup_compliance": _rate(task_stats.on_time, task_stats.due), "due_followups": task_stats.due,
            "on_time_followups": task_stats.on_time, "overdue": task_stats.overdue, "workload": task_stats.workload,
            "first_response": messaging.first_response, "average_duration": by_channel.get("Voice", {}).get("average_seconds"),
            "connected": channels[0]["positive"], "missed": messaging.missed,
            "whatsapp_delivery": channels[1]["rate"], "whatsapp_response": _rate(messaging.replies, messaging.delivered_leads),
            "whatsapp_delivered_leads": messaging.delivered_leads, "whatsapp_replies": messaging.replies,
            "sms_delivery": channels[2]["rate"],
        },
        "channels": channels, "counsellors": _counsellors(base, params, people), "campaigns": _campaigns(base, params),
    }


def _team():
    return [{"name": row.name, "label": row.full_name or row.name} for row in team()]


def _daily(first, last, lead_days, communication_days):
    days = {}
    for i in range((last - first).days + 1):
        day = first + timedelta(days=i)
        days[day] = {"day": day, "enquiries": 0, "calls": 0, "whatsapp": 0, "sms": 0}
    for row in [*lead_days, *communication_days]:
        days[row.day].update(row)
    return list(days.values())


def _counsellors(base, params, people):
    rows = _run(base, f"""
        select actor, sum(assigned) as assigned, sum(workload) as workload, sum(contacted) as contacted,
            sum(connected) as connected, sum(overdue) as overdue
        from (
            select lead_owner as actor, count(*) as assigned,
                {_counts({'workload': ACTIVE_LEAD})},
                0 as contacted, 0 as connected, 0 as overdue
            from leads where %(counsellor)s='' or lead_owner=%(counsellor)s group by lead_owner
            union all
            select actor, 0, 0, count(distinct case when {POSITIVE} then lead end),
                count(case when channel='Voice' and {POSITIVE} then 1 end), 0
            from communications group by actor
            union all
            select actor, 0, 0, 0, 0, count(*) from overdue_followups group by actor
        ) figures group by actor
    """, params, COMMUNICATION_DATA + FOLLOWUP_DATA)
    by_actor = {row.actor: row for row in rows}
    return [{**member, **by_actor.get(member["name"], dict.fromkeys(("assigned", "workload", "contacted", "connected", "overdue"), 0))}
            for member in people if not params["counsellor"] or params["counsellor"] == member["name"]]


def _visible_campaigns():
    query = frappe.get_list("UC Campaign", fields=["name", "title", "state", "creation", "created_by"],
                            limit_page_length=0, order_by="", run=False)
    return ", visible_campaigns as (" + query.replace("%", "%%") + ")"


def _campaigns(base, params):
    return _run(base, """
        select c.name, c.title, c.state, coalesce(r.eligible,0) as eligible, coalesce(r.excluded,0) as excluded,
            coalesce(a.attempted,0) as attempted, coalesce(a.delivered,0) as delivered,
            coalesce(a.failed,0) as failed, coalesce(a.attempted-a.delivered-a.failed,0) as unresolved
        from visible_campaigns c left join campaign_recipients r on r.campaign=c.name
        left join campaign_activity a on a.campaign=c.name
        where r.campaign is not null or a.campaign is not null or (
            %(programme)s='' and %(intake)s='' and %(source)s='' and %(campus)s='' and %(team)s=''
            and c.creation >= %(start)s and c.creation < %(stop)s
            and (%(counsellor)s='' or c.created_by=%(counsellor)s))
        order by c.creation desc, c.name
    """, params, COMMUNICATION_DATA + _visible_campaigns() + CAMPAIGN_RECIPIENTS + CAMPAIGN_COUNTS)


CAMPAIGN_RECIPIENTS = """,
    recipient_decisions as (
        select r.name, r.campaign, r.lead, r.eligibility_state as state, r.creation,
            row_number() over (partition by r.campaign, r.lead order by r.creation desc, r.name desc) as last_decision
        from `tabUC Campaign Recipient` r join leads l on l.name=r.lead
        join visible_campaigns c on c.name=r.campaign
        where r.creation >= %(start)s and r.creation < %(stop)s
            and (%(counsellor)s='' or c.created_by=%(counsellor)s)
    ),
    recipients as (
        select * from recipient_decisions where last_decision=1
    )
"""

CAMPAIGN_COUNTS = """,
    campaign_recipients as (
        select campaign, count(case when state='Eligible' then 1 end) as eligible,
            count(case when state<>'Eligible' then 1 end) as excluded
        from recipients group by campaign
    ),
    campaign_activity as (
        select campaign, count(*) as attempted,
            count(case when state in ('Delivered','Read') then 1 end) as delivered,
            count(case when state='Failed' then 1 end) as failed
        from communications where nullif(campaign,'') is not null group by campaign
    )
"""


@frappe.whitelist(methods=["GET"])
def drilldown(metric, value=None, offset=0, start=None, end=None, programme=None, intake=None, counsellor=None,
              source=None, campus=None, team=None, stage=None, channel=None):
    """Read the records behind a dashboard metric.

    :param value: Metric-specific filter. For the stage metric, enter an admissions stage.
    :sample: {"metric": "stage", "value": "Interested", "start": "2026-11-01", "end": "2026-11-30"}
    """
    base, _fields, params, _first, _last = _scope(start, end, programme, intake, counsellor, source, campus, team, stage, channel)
    params.update(offset=max(0, cint(offset)), value=str(value or "")[:140])
    admissions_rules = {**ADMISSIONS, "conversion": ADMISSIONS["admitted"], "stage": "stage=%(value)s",
                        "programme": "coalesce(uc_programme,'')=%(value)s", "source": "coalesce(uc_source_label,'')=%(value)s",
                        "enquiry_day": "date(creation)=%(value)s"}
    followup_rules = {"overdue": ("overdue_followups", "1=1"), "ageing": ("overdue_followups", "age=%(value)s"),
                      "followup_compliance": ("due_followups", "completed <= due"),
                      "followups_due": ("due_followups", "1=1")}
    traffic_rules = {
        "connected": f"channel='Voice' and {POSITIVE}", "average_duration": "channel='Voice' and state='Completed' and seconds is not null",
        "missed": "channel='Voice' and state in ('No Answer','Busy','Missed')",
        "whatsapp_delivery": "channel='WhatsApp' and incoming=0 and state in ('Delivered','Read')",
        "sms_delivery": "channel='SMS' and state in ('Delivered','Read')",
        "channel": "channel=%(value)s and (channel='Voice' or incoming=0)",
        "communication_day": "date(occurred)=%(value)s", "campaign_attempts": "campaign=%(value)s",
        "campaign_delivered": "campaign=%(value)s and state in ('Delivered','Read')",
        "campaign_failed": "campaign=%(value)s and state='Failed'",
        "campaign_unresolved": "campaign=%(value)s and state not in ('Delivered','Read','Failed')",
    }
    if metric in admissions_rules:
        data = ADMISSIONS_DATA
        records = f"select name as document, name as lead, stage as status, creation as occurred from admissions where {admissions_rules[metric]}"
    elif metric in followup_rules:
        data = FOLLOWUP_DATA
        table, condition = followup_rules[metric]
        records = f"select name as document, lead, status, due as occurred from {table} where {condition}"
    elif metric in traffic_rules:
        data = COMMUNICATION_DATA
        rule = traffic_rules[metric]
        if metric.startswith("campaign_"):
            data += _visible_campaigns()
            rule += " and campaign in (select name from visible_campaigns)"
        records = f"select name as document, lead, concat(channel,' · ',state) as status, occurred from communications where {rule}"
    elif metric in ("campaign_eligible", "campaign_excluded"):
        data = _visible_campaigns() + CAMPAIGN_RECIPIENTS
        condition = "state='Eligible'" if metric == "campaign_eligible" else "state<>'Eligible'"
        records = f"select name as document, lead, state as status, creation as occurred from recipients where campaign=%(value)s and {condition}"
    elif metric == "whatsapp_response":
        data = COMMUNICATION_DATA
        records = "select lead as document, lead, 'WhatsApp reply' as status, occurred from whatsapp_replies"
    elif metric == "first_response":
        data = COMMUNICATION_DATA + RESPONSE_DATA
        records = "select coalesce(nullif(name,''),lead) as document, lead, concat(round(elapsed_seconds/60,1),' min') as status, occurred from response_times"
    elif metric == "workload":
        data = ""
        records = f"""select name as document, name as lead, uc_stage as status, creation as occurred from leads
            where (%(counsellor)s='' or lead_owner=%(counsellor)s) and {WORKLOAD}"""
    elif metric == "counsellor_reached":
        data = COMMUNICATION_DATA
        records = f"""select lead as document, lead, 'Reached' as status, max(occurred) as occurred
            from communications where actor=%(counsellor)s and {POSITIVE} group by lead"""
    else:
        frappe.throw("Choose a valid dashboard metric.")
    rows = _run(base, f"""
        select r.*, l.lead_name, l.uc_programme as programme
        from ({records}) r join leads l on l.name=r.lead
        order by r.occurred desc, r.document desc limit 31 offset %(offset)s
    """, params, data)
    return {"items": rows[:30], "has_more": len(rows) > 30}
