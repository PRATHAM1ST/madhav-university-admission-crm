"""Manager intake and reviewed bulk assignment."""
import frappe

from university_communications.api import checked_text, parse
from university_communications.domain import INACTIVE_STAGES, balance_leads, fingerprint
from university_communications.permissions import require_manager


def counsellors():
    return frappe.db.sql("""
        select u.name, u.full_name, u.uc_admissions_designation as designation,
               (select count(*) from `tabCRM Lead` l where l.lead_owner = u.name
                 and coalesce(l.uc_stage, '') not in (%s, %s)) as workload
        from `tabUser` u
        where u.enabled = 1 and exists (
            select 1 from `tabHas Role` r where r.parent = u.name
                and r.parenttype = 'User' and r.role = 'Admissions Counsellor'
        )
        order by u.full_name, u.name
    """, INACTIVE_STAGES, as_dict=True)


@frappe.whitelist()
def intake_team():
    require_manager()
    return counsellors()


def move_lead(doc, user):
    doc.lead_owner = user
    doc.save()
    # The native CRM owns assignment ToDos. Only move admissions follow-ups.
    frappe.db.sql("""
        update `tabToDo` set allocated_to=%s where reference_type='CRM Lead'
            and reference_name=%s and status='Open' and uc_follow_up=1
    """, (user, doc.name))


def build_preview(leads, strategy, counsellor, designation, *, for_update=False):
    leads = parse(leads)
    if not isinstance(leads, list) or not 1 <= len(leads) <= 50 or not all(isinstance(name, str) for name in leads):
        frappe.throw("Select between 1 and 50 enquiries.")
    names = sorted({checked_text(name, "Enquiry", 140) for name in leads})
    team = {user.name: user for user in counsellors()}
    if strategy == "selective":
        counsellor = checked_text(counsellor, "Counsellor", 140)
        pool = {counsellor: team[counsellor]} if counsellor in team else {}
    elif strategy == "designation" and designation:
        pool = {name: user for name, user in team.items() if user.designation == designation}
    elif strategy == "balanced":
        pool = team
    else:
        frappe.throw("Choose a distribution method and an eligible counsellor or designation.")
    if not pool:
        frappe.throw("There are no active counsellors for this selection.")

    docs = [frappe.get_doc("CRM Lead", name, for_update=for_update) for name in names]
    for doc in docs:
        doc.check_permission("write")
    # Already-owned leads in the selection should not count twice in the plan.
    workload = {name: user.workload for name, user in pool.items()}
    for doc in docs:
        if doc.lead_owner in workload and doc.uc_stage not in INACTIVE_STAGES:
            workload[doc.lead_owner] -= 1
    targets = balance_leads(names, workload)
    rows = [{
        "name": doc.name, "lead_name": doc.lead_name, "programme": doc.uc_programme,
        "previous": doc.lead_owner, "assigned_to": targets[doc.name],
        "counsellor_name": pool[targets[doc.name]].full_name,
    } for doc in docs]
    preview_hash = fingerprint({
        "strategy": strategy, "pool": sorted(pool),
        "assignments": [(row["name"], row["previous"], row["assigned_to"]) for row in rows],
    })
    return {"items": rows, "preview_hash": preview_hash}, docs


@frappe.whitelist(methods=["POST"])
def preview(leads, strategy="balanced", counsellor=None, designation=None):
    require_manager()
    return build_preview(leads, strategy, counsellor, designation)[0]


@frappe.whitelist(methods=["POST"])
def distribute(leads, preview_hash, strategy="balanced", counsellor=None, designation=None):
    require_manager()
    plan, docs = build_preview(leads, strategy, counsellor, designation, for_update=True)
    if preview_hash != plan["preview_hash"]:
        frappe.throw("Lead ownership or the distribution plan changed. Review a fresh preview.")
    changed = 0
    for doc, row in zip(docs, plan["items"]):
        if doc.lead_owner != row["assigned_to"]:
            move_lead(doc, row["assigned_to"])
            changed += 1
    return {"assigned": changed}
