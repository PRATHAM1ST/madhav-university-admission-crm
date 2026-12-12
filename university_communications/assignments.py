"""Confirm lead assignments against a current, transactionally protected preview."""
from bisect import bisect
import json

from crm.fcrm.doctype.crm_lead.crm_lead import CRMLead
import frappe

from university_communications.api import checked_text, lock, parse
from university_communications.domain import INACTIVE_STAGES, fingerprint
from university_communications.knowledge import programme_key
from university_communications.permissions import require_lead, require_manager
from university_communications.policy import audit

ROUND_ROBIN_EVENT = "Round-robin distribution confirmed"
STRATEGIES = ("balanced", "round_robin", "programme", "selective", "designation")


def validate_assignment_rule(doc, method=None):
    if doc.document_type == "CRM Lead" and not doc.disabled:
        frappe.throw("Use Admissions Connect distribution to assign CRM Leads.")


class AdmissionsCRMLead(CRMLead):
    def assign_agent(self, agent):
        # CRM mirrors its ToDo assignee to lead_owner. Only the controller's owner change may do that.
        before = self.get_doc_before_save()
        if before and before.lead_owner != agent:
            require_manager()
        previous = frappe.flags.get("uc_lead_assignment")
        frappe.flags.uc_lead_assignment = (self.name, agent)
        try:
            return super().assign_agent(agent)
        finally:
            frappe.flags.uc_lead_assignment = previous


def validate_lead_todo(doc, method=None):
    previous = doc.get_doc_before_save()
    linked = doc.reference_type == "CRM Lead" or (previous and previous.reference_type == "CRM Lead")
    if not linked:
        return
    if previous and any(doc.get(field) != previous.get(field) for field in
                        ("reference_type", "reference_name", "allocated_to", "uc_follow_up")):
        frappe.throw("Change ownership from the lead or distribution workspace.", frappe.PermissionError)
    if doc.is_new() and not doc.uc_follow_up:
        if frappe.flags.get("uc_lead_assignment") == (doc.reference_name, doc.allocated_to):
            return
        frappe.throw("Assign this enquiry from the lead or distribution workspace.", frappe.PermissionError)
    lead = require_lead(doc.reference_name, write=True, for_update=True)
    if (doc.is_new() and (doc.allocated_to or None) != (lead.lead_owner or None)) or (
            doc.status == "Cancelled" and (not previous or previous.status != "Cancelled")):
        frappe.throw("Manage task ownership from the lead or distribution workspace.", frappe.PermissionError)


def counsellors(*, for_update=False):
    locking = "for update" if for_update else ""
    users = frappe.db.sql(f"""
        select u.name, u.full_name, u.uc_admissions_designation as designation,
            u.uc_admissions_unavailable as unavailable, u.uc_admissions_programmes as programmes
        from `tabHas Role` r inner join `tabUser` u on u.name=r.parent
        where u.enabled=1 and r.role='Admissions Counsellor' and r.parenttype='User'
        order by u.name {locking}
    """, as_dict=True)
    if not users:
        return []
    workloads = dict(frappe.db.sql(f"""
        select lead_owner, count(*) from `tabCRM Lead`
        where lead_owner in %(owners)s and coalesce(uc_stage, '') not in %(inactive)s
        group by lead_owner {locking}
    """, {"owners": tuple(row.name for row in users), "inactive": INACTIVE_STAGES}))
    for row in users:
        row.workload = workloads.get(row.name, 0)
        row.available = not row.unavailable
        row.programmes = sorted({value.strip() for value in (row.programmes or "").replace(",", "\n").splitlines()
                                 if value.strip()}, key=lambda value: (value.casefold(), value))
    return sorted(users, key=lambda row: ((row.full_name or "").casefold(), row.name))


@frappe.whitelist()
def intake_team():
    require_manager()
    return counsellors()


def transfer_open_responsibility(doc, previous_owner):
    filters = {"reference_type": "CRM Lead", "reference_name": doc.name, "status": "Open"}
    if previous_owner:
        # CRM creates the new owner's assignment. Retire the previous owner's assignment card.
        frappe.db.set_value("ToDo", {
            **filters, "allocated_to": previous_owner, "uc_follow_up": 0,
        }, "status", "Cancelled")
    frappe.db.set_value("ToDo", {**filters, "uc_follow_up": 1}, "allocated_to",
                        doc.lead_owner or None, update_modified=False)
    assigned = frappe.db.get_values("ToDo", filters, "allocated_to", pluck=True, for_update=True)
    owners = sorted({person for person in assigned if person})
    frappe.db.set_value("CRM Lead", doc.name, "_assign", json.dumps(owners) if owners else "",
                        update_modified=False)


def move_lead(doc, user):
    doc.lead_owner = user
    doc.save()


def round_robin_checkpoint(*, for_update=False):
    return frappe.db.get_value("UC Access Audit", {"action": ROUND_ROBIN_EVENT},
                               ["name", "subject_user"], as_dict=True,
                               order_by="occurred_at desc, name desc", for_update=for_update)


def build_preview(leads, strategy, counsellor, designation, *, for_update=False):
    leads = parse(leads)
    if not isinstance(leads, list) or not 1 <= len(leads) <= 50 or not all(isinstance(name, str) for name in leads):
        frappe.throw("Select between 1 and 50 enquiries.")
    names = sorted({checked_text(name, "Enquiry", 140) for name in leads})
    if strategy not in STRATEGIES:
        frappe.throw("Choose a valid distribution method.")
    if strategy == "selective":
        counsellor = checked_text(counsellor, "Counsellor", 140)
    if strategy == "designation":
        designation = checked_text(designation, "Designation", 140)
    if for_update:
        # Batch confirmations lock in one order. Current reads validate against committed workload changes.
        lock("DocType", "CRM Lead")
    team = {user.name: user for user in counsellors(for_update=for_update)}
    if strategy == "selective":
        pool = {name: user for name, user in team.items() if name == counsellor}
    else:
        pool = {name: user for name, user in team.items() if user.available
                and (strategy != "designation" or user.designation == designation)}
    specializations = {name: {programme_key(value) for value in user.programmes} for name, user in pool.items()}

    excluded, docs, versions, eligible = [], [], [], {}
    workload = {name: user.workload for name, user in pool.items()}
    for name in names:
        if not frappe.db.get_value("CRM Lead", name, "name", for_update=for_update):
            versions.append((name, None))
            excluded.append({"name": name, "reason": "Enquiry no longer exists"})
            continue
        doc = frappe.get_doc("CRM Lead", name, for_update=for_update)
        doc.check_permission("write")
        versions.append((name, str(doc.modified), doc.lead_owner, doc.uc_stage, doc.uc_programme,
                         doc.uc_reference_programme))
        row = {"name": name, "lead_name": doc.lead_name, "programme": doc.uc_programme}
        if doc.uc_stage in INACTIVE_STAGES:
            excluded.append({**row, "reason": f"Enquiry is closed ({doc.uc_stage})"})
            continue
        candidates = sorted(pool)
        if strategy == "programme":
            keys = {programme_key(doc.uc_programme), programme_key(doc.uc_reference_programme)} - {""}
            candidates = [user for user in candidates if keys & specializations[user]]
        if not candidates:
            reason = "No eligible counsellor for this selection"
            if strategy == "programme":
                reason = "No available counsellor for this programme" if doc.uc_programme else "Programme is missing"
            excluded.append({**row, "reason": reason})
            continue
        docs.append(doc)
        eligible[name] = candidates
        if doc.lead_owner in workload:
            workload[doc.lead_owner] -= 1

    checkpoint = round_robin_checkpoint(for_update=for_update) if strategy == "round_robin" else None
    last_user = checkpoint.subject_user if checkpoint else ""
    rows = []
    used = set()
    for doc in docs:
        candidates = eligible[doc.name]
        if strategy == "round_robin":
            target = candidates[bisect(candidates, last_user) % len(candidates)]
            last_user = target
        else:
            target = min(candidates, key=lambda name: (workload[name], name))
        used.update(candidates)
        workload[target] += 1
        rows.append({
            "name": doc.name, "lead_name": doc.lead_name, "programme": doc.uc_programme,
            "previous": doc.lead_owner, "previous_name": team[doc.lead_owner].full_name if doc.lead_owner in team else doc.lead_owner,
            "assigned_to": target, "counsellor_name": pool[target].full_name,
        })
    preview_hash = fingerprint({
        "strategy": strategy, "selected": names, "counsellor": counsellor or "", "designation": designation or "",
        "leads": versions, "pool": list(pool.values()), "workload": workload,
        "checkpoint": checkpoint.name if checkpoint else None,
        "assignments": [(row["name"], row["assigned_to"]) for row in rows],
        "excluded": [(row["name"], row["reason"]) for row in excluded],
    })
    return {
        "items": rows, "excluded": excluded, "preview_hash": preview_hash,
        "counsellors": [{**user, "projected_workload": workload[name]} for name, user in pool.items()
                         if name in used or strategy != "programme"],
    }, docs


@frappe.whitelist(methods=["POST"])
def preview(leads, strategy="balanced", counsellor=None, designation=None):
    require_manager()
    return build_preview(leads, strategy, counsellor, designation)[0]


@frappe.whitelist(methods=["POST"])
def distribute(leads, preview_hash, strategy="balanced", counsellor=None, designation=None):
    require_manager()
    plan, docs = build_preview(leads, strategy, counsellor, designation, for_update=True)
    if preview_hash != plan["preview_hash"]:
        frappe.throw("Lead records, counsellor availability, or workload changed. Review a fresh preview.")
    changed = 0
    for doc, row in zip(docs, plan["items"]):
        if doc.lead_owner != row["assigned_to"]:
            move_lead(doc, row["assigned_to"])
            changed += 1
    if changed and strategy == "round_robin":
        audit(ROUND_ROBIN_EVENT, target=preview_hash, subject_user=plan["items"][-1]["assigned_to"])
    return {"assigned": changed}
