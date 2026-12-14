"""Admissions call history, wrap-up and local inbound routing."""
from functools import lru_cache
from io import BytesIO
from math import sin, tau
import struct
import wave

import frappe
from frappe.utils import get_datetime, now_datetime

from university_communications.api import add_note, checked_text, lock, update_lead
from university_communications.assignments import counsellors
from university_communications.demo import require_simulation
from university_communications.domain import STAGES, VOICE_TERMINAL, fingerprint, normalize_phone
from university_communications.events import apply_dummy_status
from university_communications.permissions import require_lead, require_manager, require_staff
from university_communications.policy import audit

OUTCOMES = (
    "Interested", "Not interested", "Callback requested", "No answer", "Wrong number", "Parent contacted",
    "Application assistance required", "Documents pending", "Fee discussion required", "Campus visit requested",
    "Application guidance", "No contact", "Other",
)
MEDIUM = "Admissions Connect dummy"
CALL_FIELDS = ["name", "id", "from", "to", "reference_docname", "type", "status", "caller", "receiver", "duration",
               "start_time", "creation", "uc_connected_at", "uc_route", "uc_outcome", "uc_call_comment", "uc_call_follow_up"]
INTENT_FIELDS = ["name", "lead", "state", "reason", "creation", "crm_call_log", "scenario", "requested_by", "provider_object_id"]
ACTIVE_STATES = ("Queued", "Dispatching", "Accepted", "Ringing", "In Progress", "Unknown")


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
            "state": intent.state if intent else log.status,
            "scenario": intent.scenario if intent else None,
            "reason": intent.reason if intent else "",
            "provider_id": (intent.provider_object_id if intent else None) or (log.id if log else None),
            "recipient": (log.get("to") if log.type == "Outgoing" else log.get("from")) if log else None,
            "device": (log.get("from") if log.type == "Outgoing" else log.get("to")) if log else None,
            "direction": log.type if log else "Outgoing",
            "agent": users.get(agent, agent),
            "duration": log.duration if log else None,
            "connected_at": log.uc_connected_at if log else None,
            "route": log.uc_route if log else None,
            "outcome": log.uc_outcome if log else None,
            "note": notes.get(log.uc_call_comment) if log else None,
            "follow_up": log.uc_call_follow_up if log else None,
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
    require_staff()
    user = frappe.session.user
    outgoing = frappe.get_list("UC Outbox", filters={
        "channel": "Voice", "requested_by": user, "state": ["in", ACTIVE_STATES],
    }, fields=INTENT_FIELDS, order_by="creation desc, name desc", limit_page_length=1)
    incoming = frappe.get_list("CRM Call Log", filters={
        "medium": MEDIUM, "type": "Incoming", "receiver": user, "status": ["in", ["Ringing", "In Progress"]],
    }, fields=CALL_FIELDS, order_by="start_time desc, name desc", limit_page_length=1)
    records = call_rows(outgoing, incoming)
    return {"record": records[0] if records else None, "outcomes": OUTCOMES, "device": device_for(user)}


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
    if not doc.reference_docname:
        frappe.throw("This call has no linked enquiry.")
    require_lead(doc.reference_docname, write=write)
    return doc


@frappe.whitelist(methods=["POST"])
def wrap_up(name, outcome, note="", follow_up=None, stage=None, next_action="", lost_reason=None):
    call = permitted_log(name, write=True)
    lead = require_lead(call.reference_docname, write=True, for_update=True)
    lock("CRM Call Log", name)
    call.reload()
    if outcome not in OUTCOMES:
        frappe.throw("Choose a call outcome.")
    note = checked_text(note, "Call note", 1700, required=False)
    next_action = checked_text(next_action, "Next action", 160, required=False)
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
    comment = add_note(call.reference_docname, summary, follow_up)["name"]
    if stage:
        update_lead(call.reference_docname, stage=stage, lost_reason=lost_reason)
    if next_action:
        frappe.db.set_value("CRM Lead", lead.name, "uc_next_action", next_action)
    frappe.db.set_value("CRM Call Log", name, {
        "uc_outcome": outcome, "uc_call_comment": comment, "uc_call_follow_up": follow_up,
        "uc_wrap_hash": digest,
    })
    audit("Call summary saved", lead=call.reference_docname, target=name, reason=outcome)
    return {"name": name, "outcome": outcome}


@frappe.whitelist(methods=["POST"])
def simulate_inbound(phone, event_key, scenario="Connected"):
    from university_communications.notifications import lead_changed, lead_owner, notify

    require_manager()
    require_simulation()
    if scenario not in ("Connected", "Ringing", "Missed"):
        frappe.throw("Choose an inbound simulation.")
    try:
        caller = normalize_phone(phone)
    except ValueError as exc:
        frappe.throw(str(exc))
    account = frappe.db.get_value("UC Provider Account", {"account_key": "dummy-voice", "provider": "Dummy", "enabled": 1})
    if not account:
        frappe.throw("Enable the voice simulator before testing inbound routing.")
    key = checked_text(event_key, "Inbound event key", 100)
    sid = "dummy-in-" + fingerprint({"actor": frappe.session.user, "key": key})[:32]
    lock("UC Provider Account", account)
    existing = frappe.db.get_value("CRM Call Log", sid, ["from", "reference_docname", "receiver", "uc_route"], as_dict=True, for_update=True)
    if existing:
        if existing["from"] != caller:
            frappe.throw("This inbound event key belongs to another caller.")
        return {"call_log": sid, "route": existing.uc_route, "lead": existing.reference_docname or None,
                "agent": frappe.db.get_value("User", existing.receiver, "full_name") if existing.receiver else None}

    matches = frappe.get_all("UC Endpoint", filters={
        "channel": "Voice", "phone_e164": caller, "mapping_status": "Verified", "provider_account": account,
    }, pluck="lead", distinct=True, limit=2)
    lead = require_lead(matches[0]) if len(matches) == 1 else None
    team = {user.name: user for user in counsellors() if user.available} if lead else {}
    receiver = team.get(lead.lead_owner) if lead else None
    route = "Admissions desk"
    if receiver:
        route = "Assigned counsellor"
        lock("User", receiver.name)
        if agent_has_call(receiver.name):
            receiver = None
            route = "Admissions desk · counsellor busy"
    elif not lead:
        route += " · shared number" if matches else " · unknown caller"
    else:
        route += " · counsellor unavailable"
    state = {"Connected": "Completed", "Ringing": "Ringing", "Missed": "No Answer"}[scenario] if receiver else "No Answer"
    now = now_datetime()
    call = frappe.get_doc({
        "doctype": "CRM Call Log", "id": sid, "from": caller, "to": "+910000000000",
        "type": "Incoming", "status": state,
        "telephony_medium": "Exotel", "medium": MEDIUM,
        "receiver": receiver.name if receiver else None, "reference_doctype": "CRM Lead",
        "reference_docname": lead.name if lead else None, "start_time": now, "end_time": now if state != "Ringing" else None,
        "duration": 42 if state == "Completed" else 0, "uc_route": route,
        "uc_connected_at": now if state == "Completed" else None,
    }).insert(ignore_permissions=True)
    if lead:
        frappe.get_doc({
            "doctype": "UC Recording Asset", "lead": lead.name, "crm_call_log": call.name,
            "provider_account": account, "state": {"Completed": "Ready", "Ringing": "Pending"}.get(state, "Absent"),
            "reason": "Synthetic playback sample." if state == "Completed" else "No simulated connection.",
        }).insert(ignore_permissions=True)
    audit("Inbound call simulated", lead=call.reference_docname, target=call.name, reason=route)
    if lead:
        notify("Missed call" if state == "No Answer" else "Incoming call", "CRM Lead", lead.name,
               [receiver.name if receiver else lead_owner(lead.name)], source=call.name)
    lead_changed(call.reference_docname, "communication", receiver.name if receiver else None)
    return {"call_log": call.name, "route": route, "lead": call.reference_docname, "agent": receiver.full_name if receiver else None}


@frappe.whitelist(methods=["POST"])
def inbound_action(name, action):
    from university_communications.notifications import lead_changed, notify

    doc = permitted_log(name, write=True)
    require_simulation()
    if doc.type != "Incoming" or doc.receiver != frappe.session.user:
        frappe.throw("This incoming call was assigned to another counsellor.", frappe.PermissionError)
    transitions = {"Answer": ("Ringing", "In Progress"), "Miss": ("Ringing", "No Answer"),
                   "End": ("In Progress", "Completed")}
    if action not in transitions:
        frappe.throw("Choose an incoming call action.")
    expected, state = transitions[action]
    lock("CRM Call Log", name)
    doc.reload()
    if doc.status == state:
        return call_rows([], [doc])[0]
    if doc.status != expected:
        frappe.throw("The incoming call has already changed status.")
    now = now_datetime()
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
    lead_changed(doc.reference_docname, "communication", doc.receiver)
    doc.reload()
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
