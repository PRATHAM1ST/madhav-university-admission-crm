"""Framework-independent rules. Provider-specific qualification is deliberately separate."""
import hashlib
import json
import math
import re
import string

CHANNELS = ("WhatsApp", "SMS", "Voice")
STAGES = ("New", "Contacted", "Interested", "Application", "Application Submitted", "Admitted", "Not interested")
LOST_REASONS = ("Chose another institution", "Not eligible", "Programme mismatch", "Timing", "Financial constraints", "Unreachable", "Other")
SCENARIOS = ("Success", "Rejected", "Timeout", "Delayed", "Rate Limited")
VOICE_SCENARIOS = (*SCENARIOS, "Connected", "Busy", "No Answer")
VOICE_TERMINAL = {"Completed", "Failed", "Busy", "No Answer", "Cancelled", "Suppressed"}
INACTIVE_STAGES = ("Admitted", "Not interested")
GSM_BASIC = set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà")
GSM_EXTENDED = set("\f^{}\\[~]|€")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def balance_leads(leads, workload):
    counts = dict(workload)
    assignments = {}
    for lead in leads:
        counsellor = min(counts, key=lambda user: (counts[user], user))
        assignments[lead] = counsellor
        counts[counsellor] += 1
    return assignments


def normalize_phone(value):
    value = re.sub(r"[\s()-]", "", str(value or ""))
    if re.fullmatch(r"[6-9]\d{9}", value):
        value = "+91" + value
    if not re.fullmatch(r"\+[1-9]\d{7,14}", value):
        raise ValueError("Enter a valid phone number with country code, or a 10-digit Indian mobile number.")
    return value


def render_template(body, variables):
    fields = {name for _, name, _, _ in string.Formatter().parse(body) if name is not None}
    if fields - {"first_name", "programme"} or fields != set(variables):
        raise ValueError("Template variables do not match the approved revision.")
    if any(not isinstance(v, str) or not v.strip() or len(v) > 160 for v in variables.values()):
        raise ValueError("Template values must be non-empty text of at most 160 characters.")
    return body.format(**variables)


def sms_segments(body):
    gsm = all(c in GSM_BASIC or c in GSM_EXTENDED for c in body)
    units = sum(2 if c in GSM_EXTENDED else 1 for c in body) if gsm else len(body.encode("utf-16-be")) // 2
    single, multi = (160, 153) if gsm else (70, 67)
    return {"encoding": "GSM-7" if gsm else "UTF-16", "units": units, "segments": 0 if not units else (1 if units <= single else math.ceil(units / multi))}


def project_status(current, incoming, channel):
    if channel == "Voice":
        ranks = {"Accepted": 1, "Ringing": 2, "In Progress": 3}
        if incoming not in {*ranks, "Completed", "Failed", "Busy", "No Answer"}:
            raise ValueError("This receipt is not valid for this channel.")
        if current in VOICE_TERMINAL:
            return current
        if incoming in VOICE_TERMINAL or ranks[incoming] > ranks.get(current, 0):
            return incoming
        return current

    ranks = {"Accepted": 1, "Sent": 2, "Delivered": 3, "Read": 4}
    if incoming not in {*ranks, "Failed"} or (channel == "SMS" and incoming == "Read"):
        raise ValueError("This receipt is not valid for this channel.")
    if current in {"Cancelled", "Suppressed"}:
        return current
    if incoming == "Failed":
        return current if current in {"Delivered", "Read", "Completed"} else incoming
    if current == "Failed" and incoming not in {"Delivered", "Read", "Completed"}:
        return current
    return incoming if ranks.get(incoming, 0) > ranks.get(current, 0) else current
