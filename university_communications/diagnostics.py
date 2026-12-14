"""Manager views of the simulated provider lifecycle. Return only operational metadata."""
from collections import defaultdict
from datetime import timedelta

import frappe
from frappe.utils import cint, now_datetime
from frappe.utils.background_jobs import get_queue, get_workers
from frappe.utils.scheduler import is_scheduler_inactive
from redis.exceptions import RedisError

from university_communications.demo import simulation_enabled
from university_communications.permissions import require_lead, require_manager
from university_communications.providers import get_provider


PAGE_SIZE = 20
PENDING = {"Dispatching", "Accepted", "Sent", "Ringing", "In Progress"}
CAPABILITIES = {
    "WhatsApp": "Templates, replies, media and read receipts",
    "SMS": "Approved templates and delivery receipts",
    "Voice": "Call routing, status and sample recordings",
}


def by_account(rows):
    return {row.provider_account: row.latest for row in rows}


@frappe.whitelist(methods=["GET"])
def health():
    require_manager()
    accounts = frappe.get_all("UC Provider Account", fields=["name", "title", "channel", "provider", "enabled", "sender_identity"],
                              order_by="channel asc, name asc")
    totals = defaultdict(dict)
    for row in frappe.get_all("UC Outbox", fields=["provider_account", "state", "count(name) as total", "min(creation) as oldest"],
                              group_by="provider_account, state"):
        totals[row.provider_account][row.state] = row
    accepted = by_account(frappe.get_all("UC Dispatch Attempt", filters={"outcome": "Accepted"},
                          fields=["provider_account", "max(completed_at) as latest"], group_by="provider_account"))
    callbacks = by_account(frappe.get_all("UC Provider Event", filters={"event_type": ["in", ["Status", "Incoming"]]},
                           fields=["provider_account", "max(occurred_at) as latest"], group_by="provider_account"))
    demo = simulation_enabled()
    for account in accounts:
        counts = totals[account.name]
        account.update(
            queued=counts["Queued"].total if "Queued" in counts else 0,
            oldest_queued=counts["Queued"].oldest if "Queued" in counts else None,
            pending=sum(row.total for state, row in counts.items() if state in PENDING),
            failed=counts["Failed"].total if "Failed" in counts else 0,
            unknown=counts["Unknown"].total if "Unknown" in counts else 0,
            capabilities=CAPABILITIES.get(account.channel),
            last_accepted=accepted.get(account.name),
            last_callback=callbacks.get(account.name),
        )
        try:
            provider = get_provider(account, frappe.conf.get("uc_mock_endpoints"))
        except (ValueError, TypeError, AttributeError, KeyError):
            account.update(connection="Invalid configuration", endpoint=None)
        else:
            account.update(connection="Ready" if demo and account.enabled else "Paused", endpoint=provider.origin)
    try:
        workers = len(get_workers(get_queue("short")))
    except (RedisError, OSError):
        workers = None
    last_sweep = frappe.db.get_value("Scheduled Job Type", {"method": "university_communications.dispatch.sweep"}, "last_execution")
    if is_scheduler_inactive(verbose=False):
        scheduler = "Disabled"
    elif last_sweep and last_sweep >= now_datetime() - timedelta(minutes=5):
        scheduler = "Recent sweep"
    else:
        scheduler = "Awaiting sweep"
    return {"accounts": accounts, "demo": demo, "short_workers": workers, "scheduler": scheduler, "last_sweep": last_sweep}


@frappe.whitelist(methods=["GET"])
def requests(offset=0, issue_only=0):
    require_manager()
    # The native CRM predicate includes role permissions and individual User Permissions.
    visible = frappe.get_list("CRM Lead", fields=["name"], limit_page_length=0, order_by="", run=False)
    if not isinstance(visible, str):
        frappe.throw("Enquiry read permission is required.", frappe.PermissionError)
    rows = frappe.db.sql(f"""
        select o.name, o.lead, o.channel, o.state, o.operation, o.creation, o.modified,
               (select max(e.occurred_at) from `tabUC Provider Event` e
                where e.outbox=o.name and e.event_type='Status') as last_callback
        from `tabUC Outbox` o
        join ({visible.replace("%", "%%")}) visible on visible.name=o.lead
        where (%(issues)s=0 or o.state in ('Failed','Unknown','Suppressed'))
        order by o.creation desc, o.name desc
        limit %(limit)s offset %(offset)s
    """, {"issues": bool(cint(issue_only)), "limit": PAGE_SIZE + 1, "offset": max(0, cint(offset))}, as_dict=True)
    return {"items": rows[:PAGE_SIZE], "has_more": len(rows) > PAGE_SIZE}


@frappe.whitelist(methods=["GET"])
def lifecycle(name):
    require_manager()
    intent = frappe.get_doc("UC Outbox", name)
    require_lead(intent.lead)
    attempts = frappe.get_all(
        "UC Dispatch Attempt", filters={"outbox": name}, limit_page_length=20,
        fields=["attempt_number", "started_at", "completed_at", "outcome", "provider_object_id"],
        order_by="attempt_number desc, name desc",
    )
    events = frappe.get_all(
        "UC Provider Event", filters={"outbox": name}, limit_page_length=30,
        fields=["event_type", "normalized_status", "occurred_at", "processing_state"],
        order_by="occurred_at desc, name desc",
    )
    return {
        "name": intent.name, "lead": intent.lead, "channel": intent.channel, "operation": intent.operation,
        "state": intent.state, "creation": intent.creation, "modified": intent.modified,
        "provider_object_id": intent.provider_object_id, "scenario": intent.scenario,
        "reason": intent.reason, "attempts": attempts, "events": events,
    }
