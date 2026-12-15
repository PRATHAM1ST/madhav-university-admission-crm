"""Admissions call history, wrap-up and local inbound routing."""
from datetime import timedelta
from functools import lru_cache
from io import BytesIO
from math import sin, tau
import json
import struct
import wave

import frappe
from frappe.utils import cint, get_datetime, now_datetime

from university_communications.api import add_note, checked_text, lock, parse, update_lead
from university_communications.assignments import counsellors
from university_communications.demo import require_simulation, simulation_enabled
from university_communications.domain import STAGES, VOICE_TERMINAL, fingerprint, normalize_phone
from university_communications.events import apply_dummy_status
from university_communications.notifications import invalidate, lead_changed, lead_owner, notify
from university_communications.permissions import is_manager, require_lead, require_manager, require_staff
from university_communications.policy import audit

OUTCOMES = (
    "Interested", "Not interested", "Callback requested", "No answer", "Wrong number", "Parent contacted",
    "Application assistance required", "Documents pending", "Fee discussion required", "Campus visit requested",
    "Application guidance", "No contact", "Other",
)
MEDIUM = "Admissions Connect dummy"
CALL_FIELDS = ["name", "id", "from", "to", "reference_docname", "type", "status", "caller", "receiver", "duration",
               "start_time", "creation", "uc_connected_at", "uc_route", "uc_outcome", "uc_call_comment",
               "uc_call_follow_up", "uc_queue_until", "uc_offer_until", "uc_intake_note"]
INTENT_FIELDS = ["name", "lead", "state", "reason", "creation", "crm_call_log", "scenario", "requested_by", "provider_object_id"]
ACTIVE_STATES = ("Queued", "Dispatching", "Accepted", "Ringing", "In Progress", "Unknown")
INBOUND_FILTER = {"medium": MEDIUM, "type": "Incoming", "reference_doctype": "CRM Lead"}
WRAP_STATES = sorted(VOICE_TERMINAL - {"Cancelled", "Suppressed"})


def inbound_account():
    return frappe.db.get_value("UC Provider Account", {"account_key": "dummy-voice", "provider": "Dummy", "enabled": 1})


def simulation_deadline(now, key, default, maximum):
    seconds = cint(frappe.conf.get(key, default))
    return now + timedelta(seconds=max(5, min(seconds, maximum)))


def receiver_for(owner, linked, team):
    if linked:
        candidates = [team[owner]] if owner in team else []
    else:
        recent = dict(frappe.db.sql("""
            select receiver, max(start_time) from `tabCRM Call Log`
            where medium=%s and type='Incoming' and receiver is not null group by receiver
        """, (MEDIUM,)))
        candidates = sorted(team.values(), key=lambda person: (str(recent.get(person.name, "")), person.name))
    for member in candidates:
        current = frappe.db.get_value("User", member.name, ["enabled", "uc_admissions_unavailable"],
                                      as_dict=True, for_update=True)
        if current and current.enabled and not current.uc_admissions_unavailable and not agent_has_call(member.name):
            return member
    return None


def intake_recipient(log):
    if log.reference_docname or log.type != "Incoming":
        return log.get("to") if log.type == "Outgoing" else log.get("from")
    number = log.get("from") or ""
    return f"Number ending in {number[-4:]}" if number else None


def agent_has_call(user):
    return bool(frappe.db.get_value("UC Outbox", {
        "channel": "Voice", "requested_by": user, "state": ["in", ACTIVE_STATES],
    }, for_update=True) or frappe.db.get_value("CRM Call Log", {
        "medium": MEDIUM, "type": "Incoming", "receiver": user, "status": ["in", ["Ringing", "In Progress"]],
    }, for_update=True))


def device_for(user):
    return frappe.db.get_value("CRM Telephony Agent", {"user": user}, "mobile_no") or "+910000000001"


def call_rows(intents, logs):
    call_ids = [row.crm_call_log for row in intents if row.crm_call_log]
    outbound = frappe.get_list("CRM Call Log", filters={"name": ["in", call_ids]}, fields=CALL_FIELDS,
                               limit_page_length=len(call_ids)) if call_ids else []
    log_by_name = {row.name: row for row in [*logs, *outbound]}
    lead_ids = {row.lead for row in intents} | {row.reference_docname for row in logs if row.reference_docname}
    lead_names = {row.name: row.lead_name for row in frappe.get_all(
        "CRM Lead", filters={"name": ["in", list(lead_ids)]}, fields=["name", "lead_name"],
    )} if lead_ids else {}
    user_ids = {row.caller or row.receiver for row in log_by_name.values()} | {row.requested_by for row in intents}
    users = {row.name: row.full_name for row in frappe.get_all(
        "User", filters={"name": ["in", list(user_ids - {None, ""})]}, fields=["name", "full_name"],
    )} if user_ids - {None, ""} else {}
    recordings = {row.crm_call_log: row.state for row in frappe.get_list(
        "UC Recording Asset", filters={"crm_call_log": ["in", list(log_by_name)]},
        fields=["crm_call_log", "state"], limit_page_length=0,
    )} if log_by_name else {}
    note_ids = [row.uc_call_comment for row in log_by_name.values() if row.uc_call_comment]
    notes = {row.name: row.content for row in frappe.get_all(
        "Comment", filters={"name": ["in", note_ids]}, fields=["name", "content"],
    )} if note_ids else {}
    records = []
    for intent, log in [(row, log_by_name.get(row.crm_call_log)) for row in intents] + [(None, row) for row in logs]:
        lead = intent.lead if intent else log.reference_docname
        agent = (log.caller or log.receiver) if log else intent.requested_by
        records.append({
            "id": intent.name if intent else log.name,
            "intent": intent.name if intent else None,
            "call_log": log.name if log else None,
            "lead": lead, "lead_name": lead_names.get(lead, lead or "Unlinked caller"),
            "creation": intent.creation if intent else log.start_time or log.creation,
            "state": intent.state if intent else "Waiting" if log.status == "Queued" else log.status,
            "scenario": intent.scenario if intent else None,
            "reason": intent.reason if intent else "",
            "provider_id": (intent.provider_object_id if intent else None) or (log.id if log else None),
            "recipient": intake_recipient(log) if log else None,
            "device": (log.get("from") if log.type == "Outgoing" else log.get("to")) if log else None,
            "direction": log.type if log else "Outgoing",
            "agent": users.get(agent, agent),
            "duration": log.duration if log else None,
            "connected_at": log.uc_connected_at if log else None,
            "route": log.uc_route if log else None,
            "outcome": log.uc_outcome if log else None,
            "note": (notes.get(log.uc_call_comment) or log.uc_intake_note) if log else None,
            "follow_up": log.uc_call_follow_up if log else None,
            "offer_until": log.uc_offer_until if log else None,
            "assigned_to_me": agent == frappe.session.user,
            "can_control": agent == frappe.session.user or bool(intent and is_manager()),
            "can_wrap": bool(log and (agent == frappe.session.user or (lead and is_manager()))),
            "recording": recordings.get(log.name, "Absent") if log else "Absent",
        })
    return sorted(records, key=lambda row: (str(row["creation"] or ""), row["id"]), reverse=True)


@frappe.whitelist()
def history(lead=None):
    require_staff()
    if lead:
        require_lead(lead)
    filters = {"channel": "Voice"}
    incoming = {"type": "Incoming", "medium": MEDIUM, "reference_doctype": "CRM Lead"}
    if lead:
        filters["lead"] = lead
        incoming["reference_docname"] = lead
    intents = frappe.get_list("UC Outbox", filters=filters, fields=INTENT_FIELDS, order_by="creation desc, name desc", limit_page_length=100)
    logs = frappe.get_list("CRM Call Log", filters=incoming, fields=CALL_FIELDS, order_by="start_time desc, name desc", limit_page_length=100)
    native_logs = frappe.get_list(
        "CRM Call Log",
        filters={"reference_doctype": "CRM Lead", "reference_docname": lead, "telephony_medium": "Exotel", "medium": ["!=", MEDIUM]},
        fields=["name", "type", "status", "start_time", "creation", "duration"],
        order_by="start_time desc, creation desc, name desc", limit_page_length=30,
    ) if lead else []
    return {"items": call_rows(intents, logs)[:100], "outcomes": OUTCOMES, "native_logs": native_logs}


@frappe.whitelist()
def active_call():
    result = call_center()
    return {"record": result["active"][0] if result["active"] else None, "outcomes": OUTCOMES, "device": result["device"]}


@frappe.whitelist(methods=["GET"])
def call_center():
    require_staff()
    user = frappe.session.user
    outgoing = frappe.get_list("UC Outbox", filters={
        "channel": "Voice", "requested_by": user, "state": ["in", ACTIVE_STATES],
    }, fields=INTENT_FIELDS, order_by="creation desc, name desc", limit_page_length=20)
    incoming = frappe.get_list("CRM Call Log", filters={
        **INBOUND_FILTER, "receiver": user, "status": ["in", ["Ringing", "In Progress"]],
    }, fields=CALL_FIELDS, order_by="start_time desc, name desc", limit_page_length=20)
    unlinked = {**INBOUND_FILTER, "receiver": user, "reference_docname": ["is", "not set"]}
    if not is_manager():
        # Native Call Log remains lead-scoped. This RPC grants only the assigned intake agent access.
        incoming += frappe.get_all("CRM Call Log", filters={
            **unlinked, "status": ["in", ["Ringing", "In Progress"]],
        }, fields=CALL_FIELDS, order_by="start_time desc, name desc", limit_page_length=20)
    wrap = frappe.get_list("CRM Call Log", filters=[
        ["medium", "=", MEDIUM], ["status", "in", WRAP_STATES], ["uc_outcome", "is", "not set"],
    ], or_filters=[["caller", "=", user], ["receiver", "=", user]], fields=CALL_FIELDS,
        order_by="start_time desc, name desc", limit_page_length=20)
    if not is_manager():
        wrap += frappe.get_all("CRM Call Log", filters={**unlinked, "status": ["in", WRAP_STATES],
            "uc_outcome": ["is", "not set"]}, fields=CALL_FIELDS, order_by="start_time desc, name desc", limit_page_length=20)
    manager = is_manager()
    waiting = frappe.db.sql("""
        select log.name, log.start_time, log.uc_queue_until, log.uc_route
          from `tabCRM Call Log` log left join `tabCRM Lead` lead on lead.name=log.reference_docname
         where log.medium=%s and log.type='Incoming' and log.status='Queued'
           and (log.reference_docname is null or log.reference_docname='' or lead.lead_owner=%s or %s)
         order by log.start_time, log.name limit 50
    """, (MEDIUM, user, int(manager)), as_dict=True)
    return {"active": call_rows(outgoing, incoming), "wrap_up": call_rows([], wrap), "waiting": waiting,
            "outcomes": OUTCOMES, "device": device_for(user)}


@frappe.whitelist()
def status(intent):
    doc = permitted_intent(intent)
    return call_rows([doc], [])[0]


def permitted_intent(name, write=False):
    require_staff()
    doc = frappe.get_doc("UC Outbox", name)
    require_lead(doc.lead, write=write)
    if doc.channel != "Voice":
        frappe.throw("Choose a voice request.")
    return doc


@frappe.whitelist(methods=["POST"])
def end(intent):
    doc = permitted_intent(intent, write=True)
    require_simulation()
    lock("UC Outbox", intent)
    doc.reload()
    if doc.state == "Completed":
        return {"name": intent, "state": doc.state}
    if doc.scenario != "Connected" or doc.state != "In Progress":
        frappe.throw("Only a connected simulation can be ended here.")
    return apply_dummy_status(doc, "Completed")


def permitted_log(name, write=False):
    require_staff()
    doc = frappe.get_doc("CRM Call Log", name)
    if doc.medium != MEDIUM or doc.reference_doctype != "CRM Lead":
        frappe.throw("Choose an Admissions Connect simulation.")
    if doc.reference_docname:
        require_lead(doc.reference_docname, write=write)
    elif doc.type != "Incoming" or (doc.receiver != frappe.session.user and (write or not is_manager())):
        frappe.throw("This call is unavailable.", frappe.PermissionError)
    return doc


@frappe.whitelist(methods=["GET"])
def lookup(name):
    return call_rows([], [permitted_log(name)])[0]


def permitted_draft(name):
    doc = permitted_log(name, write=True)
    if (doc.receiver if doc.type == "Incoming" else doc.caller) != frappe.session.user:
        frappe.throw("Only the assigned agent can access this call draft.", frappe.PermissionError)
    return doc


@frappe.whitelist(methods=["GET"])
def draft(name):
    doc = permitted_draft(name)
    return {"values": parse(doc.uc_call_draft) or {}, "revision": doc.uc_call_draft_revision or 0}


@frappe.whitelist(methods=["POST"])
def save_draft(name, revision, values):
    doc = permitted_draft(name)
    if doc.reference_docname:
        require_lead(doc.reference_docname, write=True, for_update=True)
    doc = frappe.get_doc("CRM Call Log", name, for_update=True)
    if doc.uc_outcome:
        frappe.throw("This call already has a saved summary.")
    values = parse(values)
    if not isinstance(values, dict):
        frappe.throw("Choose valid call draft fields.")
    limits = {"outcome": 80, "note": 1700, "followUp": 32, "stage": 80, "nextAction": 160, "lostReason": 120}
    clean = {key: checked_text(values.get(key), key, limit, required=False) for key, limit in limits.items()}
    current = doc.uc_call_draft_revision or 0
    if (parse(doc.uc_call_draft) or {}) == clean:
        return {"revision": current}
    if cint(revision) != current:
        frappe.throw("The call draft changed in another tab. Reopen call details to read the saved draft.")
    frappe.db.set_value("CRM Call Log", name, {"uc_call_draft": json.dumps(clean), "uc_call_draft_revision": current + 1})
    return {"revision": current + 1}


@frappe.whitelist(methods=["POST"])
def wrap_up(name, outcome, note="", follow_up=None, stage=None, next_action="", lost_reason=None):
    """Save the final outcome of a completed or missed call.

    :param outcome: Counselling outcome recorded against the call.
    :example outcome: "Interested"
    :sample: {"outcome": "Interested", "note": "The applicant asked for a campus visit."}
    """
    call = permitted_log(name, write=True)
    lead = require_lead(call.reference_docname, write=True, for_update=True) if call.reference_docname else None
    call = frappe.get_doc("CRM Call Log", name, for_update=True)
    if outcome not in OUTCOMES:
        frappe.throw("Choose a call outcome.")
    note = checked_text(note, "Call note", 1700, required=False)
    next_action = checked_text(next_action, "Next action", 160, required=False)
    if not lead and (stage or next_action or lost_reason):
        frappe.throw("Link an enquiry before changing its admissions details.")
    if follow_up:
        follow_up = str(get_datetime(follow_up))
    if stage and stage not in STAGES:
        frappe.throw("Choose a valid admission stage.")
    if outcome == "Callback requested" and not follow_up:
        frappe.throw("Set a follow-up time for the callback.")
    summary_key = {"outcome": outcome, "note": note, "follow_up": follow_up or None}
    if stage or next_action:
        summary_key.update(stage=stage, next_action=next_action)
    if lost_reason:
        summary_key["lost_reason"] = lost_reason
    digest = fingerprint(summary_key)
    if call.uc_wrap_hash:
        if call.uc_wrap_hash != digest:
            frappe.throw("This call already has a saved summary.")
        return {"name": name, "outcome": call.uc_outcome}
    if call.status not in VOICE_TERMINAL or call.status in {"Cancelled", "Suppressed"}:
        frappe.throw("Wait for a final call status before saving the summary.")
    summary = f"{call.type} call · {outcome}" + (f"\n{note}" if note else "")
    if next_action:
        summary += f"\nNext action: {next_action}"
    comment = add_note(lead.name, summary, follow_up)["name"] if lead else None
    if stage:
        update_lead(call.reference_docname, stage=stage, lost_reason=lost_reason)
    if next_action:
        frappe.db.set_value("CRM Lead", lead.name, "uc_next_action", next_action)
    frappe.db.set_value("CRM Call Log", name, {
        "uc_outcome": outcome, "uc_call_comment": comment, "uc_call_follow_up": follow_up,
        "uc_wrap_hash": digest, "uc_intake_note": None if lead else note, "uc_call_draft": None,
    })
    audit("Call summary saved", lead=call.reference_docname, target=name, reason=outcome)
    lead_changed(call.reference_docname, "voice", call.receiver or call.caller)
    return {"name": name, "outcome": outcome}


@frappe.whitelist(methods=["POST"])
def simulate_inbound(phone, event_key, scenario="Connected"):
    require_manager()
    require_simulation()
    if scenario not in ("Connected", "Ringing", "Missed"):
        frappe.throw("Choose an inbound simulation.")
    try:
        caller = normalize_phone(phone)
    except ValueError as exc:
        frappe.throw(str(exc))
    account = inbound_account()
    if not account:
        frappe.throw("Enable the voice simulator before testing inbound routing.")
    key = checked_text(event_key, "Inbound event key", 100)
    sid = "dummy-in-" + fingerprint({"actor": frappe.session.user, "key": key})[:32]
    lock("UC Provider Account", account)
    existing = frappe.db.get_value("CRM Call Log", sid, ["from", "reference_docname", "receiver", "uc_route", "status"], as_dict=True, for_update=True)
    if existing:
        if existing["from"] != caller:
            frappe.throw("This inbound event key belongs to another caller.")
        return {"call_log": sid, "route": existing.uc_route, "lead": existing.reference_docname or None,
                "state": "Waiting" if existing.status == "Queued" else existing.status,
                "agent": frappe.db.get_value("User", existing.receiver, "full_name") if existing.receiver else None}

    matches = frappe.get_all("UC Endpoint", filters={
        "channel": "Voice", "phone_e164": caller, "mapping_status": "Verified", "provider_account": account,
    }, pluck="lead", distinct=True, limit=2)
    lead = require_lead(matches[0]) if len(matches) == 1 else None
    team = {user.name: user for user in counsellors() if user.available}
    advance_waiting(account, team)
    receiver = receiver_for(lead.lead_owner if lead else None, bool(lead), team)
    route = "Assigned counsellor" if lead else "Admissions desk · shared number" if matches else "Admissions desk · unknown caller"
    if scenario == "Missed":
        state = "No Answer"
    elif not receiver:
        state = "Queued"
        if lead:
            route += " · waiting for owner"
    else:
        state = "Completed" if scenario == "Connected" else "Ringing"
    now = now_datetime()
    call = frappe.get_doc({
        "doctype": "CRM Call Log", "id": sid, "from": caller, "to": "+910000000000",
        "type": "Incoming", "status": state,
        "telephony_medium": "Exotel", "medium": MEDIUM,
        "receiver": receiver.name if receiver else None, "reference_doctype": "CRM Lead",
        "reference_docname": lead.name if lead else None, "start_time": now,
        "end_time": now if state in VOICE_TERMINAL else None,
        "duration": 42 if state == "Completed" else 0, "uc_route": route,
        "uc_connected_at": now if state == "Completed" else None,
        "uc_queue_until": simulation_deadline(now, "uc_sim_call_wait_seconds", 120, 600) if state == "Queued" else None,
        "uc_offer_until": simulation_deadline(now, "uc_sim_call_offer_seconds", 30, 120) if state == "Ringing" else None,
    }).insert(ignore_permissions=True)
    if lead:
        frappe.get_doc({
            "doctype": "UC Recording Asset", "lead": lead.name, "crm_call_log": call.name,
            "provider_account": account, "state": {"Completed": "Ready", "Ringing": "Pending"}.get(state, "Absent"),
            "reason": "Synthetic playback sample." if state == "Completed" else "No simulated connection.",
        }).insert(ignore_permissions=True)
    audit("Inbound call simulated", lead=call.reference_docname, target=call.name, reason=route)
    if lead:
        notify({"No Answer": "Missed call", "Queued": "Waiting call"}.get(state, "Incoming call"), "CRM Lead", lead.name,
               [receiver.name if receiver else lead_owner(lead.name)], source=call.name)
    lead_changed(call.reference_docname, "communication", receiver.name if receiver else None)
    if not lead and state == "Queued":
        invalidate(team, "voice")
    return {"call_log": call.name, "route": route, "lead": call.reference_docname,
            "state": "Waiting" if state == "Queued" else state, "agent": receiver.full_name if receiver else None}


def advance_waiting(account, team):
    """Run under the simulator account lock. Reservations share the outbound User lock."""
    now = now_datetime()
    candidates = frappe.db.sql("""
        select name from `tabCRM Call Log`
         where medium=%s and type='Incoming' and reference_doctype='CRM Lead'
           and (status='Queued' or (status='Ringing' and uc_offer_until <= %s))
         order by start_time, name limit 100
    """, (MEDIUM, now), pluck=True)
    pool_changed = False
    for name in candidates:
        doc = frappe.get_doc("CRM Call Log", name, for_update=True)
        if doc.status == "Ringing" and doc.uc_offer_until and doc.uc_offer_until <= now:
            finish_waiting(doc, now, "Offer expired")
            continue
        if doc.status != "Queued":
            continue
        if doc.uc_queue_until and doc.uc_queue_until <= now:
            finish_waiting(doc, now, "Wait expired")
            pool_changed |= not bool(doc.reference_docname)
            continue
        receiver = receiver_for(lead_owner(doc.reference_docname), bool(doc.reference_docname), team)
        if not receiver:
            continue
        frappe.db.set_value("CRM Call Log", name, {
            "receiver": receiver.name, "status": "Ringing",
            "uc_offer_until": simulation_deadline(now, "uc_sim_call_offer_seconds", 30, 120),
        })
        if doc.reference_docname:
            asset = frappe.db.get_value("UC Recording Asset", {"crm_call_log": name, "provider_account": account})
            if asset:
                frappe.db.set_value("UC Recording Asset", asset, "state", "Pending")
            notify("Incoming call", "CRM Lead", doc.reference_docname, [receiver.name], source=name)
        lead_changed(doc.reference_docname, "voice", receiver.name)
        pool_changed |= not bool(doc.reference_docname)
    if pool_changed:
        invalidate(team, "voice")


def finish_waiting(doc, now, reason):

    frappe.db.set_value("CRM Call Log", doc.name, {
        "status": "No Answer", "end_time": now, "uc_route": f"{doc.uc_route} · {reason}",
    })
    asset = frappe.db.get_value("UC Recording Asset", {"crm_call_log": doc.name, "state": "Pending"})
    if asset:
        frappe.db.set_value("UC Recording Asset", asset, "state", "Absent")
    if doc.reference_docname:
        notify("Missed call", "CRM Lead", doc.reference_docname,
               [doc.receiver or lead_owner(doc.reference_docname)], source=doc.name)
    lead_changed(doc.reference_docname, "voice", doc.receiver)


def sweep_waiting():
    if not simulation_enabled():
        return
    account = inbound_account()
    if account:
        lock("UC Provider Account", account)
        advance_waiting(account, {user.name: user for user in counsellors() if user.available})


def schedule_waiting():
    frappe.enqueue("university_communications.calls.sweep_waiting", queue="short", enqueue_after_commit=True)


@frappe.whitelist(methods=["POST"])
def inbound_action(name, action):
    """Apply the selected action to a simulated incoming call.

    :param action: Use Answer or Miss while ringing and End once the call is in progress.
    :example action: "Answer"
    :choices action: ["Answer", "Miss", "End"]
    """
    doc = permitted_log(name, write=True)
    require_simulation()
    if doc.type != "Incoming" or doc.receiver != frappe.session.user:
        frappe.throw("This incoming call was assigned to another counsellor.", frappe.PermissionError)
    transitions = {"Answer": ("Ringing", "In Progress"), "Miss": ("Ringing", "No Answer"),
                   "End": ("In Progress", "Completed")}
    if action not in transitions:
        frappe.throw("Choose an incoming call action.")
    expected, state = transitions[action]
    doc = frappe.get_doc("CRM Call Log", name, for_update=True)
    if doc.receiver != frappe.session.user:
        frappe.throw("This incoming call was assigned to another counsellor.", frappe.PermissionError)
    if doc.status == state:
        return call_rows([], [doc])[0]
    if doc.status != expected:
        frappe.throw("The incoming call has already changed status.")
    now = now_datetime()
    if action == "Answer" and doc.uc_offer_until and doc.uc_offer_until <= now:
        frappe.throw("This call offer expired. Refresh the Call Center.")
    values = {"status": state}
    if action == "Answer":
        values["uc_connected_at"] = now
    else:
        duration = int((now - get_datetime(doc.uc_connected_at)).total_seconds()) if doc.uc_connected_at else 0
        values.update(end_time=now, duration=max(0, duration))
        recording = frappe.db.get_value("UC Recording Asset", {"crm_call_log": name, "state": "Pending"})
        if recording:
            frappe.db.set_value("UC Recording Asset", recording, "state", "Ready" if action == "End" else "Absent")
    frappe.db.set_value("CRM Call Log", name, values)
    if action == "Miss":
        notify("Missed call", "CRM Lead", doc.reference_docname, [doc.receiver], source=name)
    if action != "Answer":
        schedule_waiting()
    lead_changed(doc.reference_docname, "communication", doc.receiver)
    doc.reload()
    return call_rows([], [doc])[0]


@frappe.whitelist(methods=["POST"])
def abandon_waiting(name):
    require_manager()
    require_simulation()
    doc = frappe.get_doc("CRM Call Log", name, for_update=True)
    if doc.medium != MEDIUM or doc.type != "Incoming" or doc.status != "Queued":
        frappe.throw("Choose a waiting simulated call.")
    finish_waiting(doc, now_datetime(), "Caller abandoned")
    return {"name": name, "state": "No Answer"}


@frappe.whitelist(methods=["POST"])
def link_intake(name, lead, evidence):
    require_simulation()
    doc = permitted_log(name, write=True)
    if doc.type != "Incoming" or doc.receiver != frappe.session.user:
        frappe.throw("Only the assigned intake agent can link this call.", frappe.PermissionError)
    evidence = checked_text(evidence, "Identity confirmation", 500)
    require_lead(lead, write=True, for_update=True)
    doc = frappe.get_doc("CRM Call Log", name, for_update=True)
    if doc.reference_docname == lead:
        return call_rows([], [doc])[0]
    if doc.reference_docname or doc.status not in ("In Progress", "Completed") or doc.uc_outcome:
        frappe.throw("Link an answered intake call before saving its summary.")
    frappe.db.set_value("CRM Call Log", name, "reference_docname", lead)
    audit("Inbound call linked", lead=lead, target=name, reason=evidence)
    lead_changed(lead, "voice", doc.receiver)
    doc.reference_docname = lead
    return call_rows([], [doc])[0]


@lru_cache(maxsize=1)
def sample_audio():
    data = BytesIO()
    rate = 8000
    with wave.open(data, "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        for frequency in (440, 0, 660, 0, 520):
            frames = [int(1600 * sin(tau * frequency * i / rate) * sin(tau * i / rate) ** 2)
                      for i in range(rate // 2)]
            audio.writeframes(struct.pack(f"<{len(frames)}h", *frames))
    return data.getvalue()


@frappe.whitelist(methods=["GET"])
def recording(name):
    call = permitted_log(name)
    if not frappe.db.exists("UC Recording Asset", {"crm_call_log": call.name, "state": "Ready"}):
        frappe.throw("A playback sample is unavailable for this call.")
    audit("Recording played", lead=call.reference_docname, target=call.name)
    frappe.db.commit()
    frappe.local.response.update({
        "type": "download", "filename": "simulated-call.wav", "filecontent": sample_audio(),
        "content_type": "audio/wav", "display_content_as": "inline",
    })
