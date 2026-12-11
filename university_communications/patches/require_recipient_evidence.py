import frappe


def execute():
    frappe.db.sql("""
        update `tabUC Endpoint` e
        join `tabCRM Lead` lead on lead.name=e.lead
        set e.mapping_status=if(lead.uc_is_demo=1, 'Verified', 'Review'),
            e.verification_evidence=if(lead.uc_is_demo=1, 'Fictional demo fixture', null),
            e.verified_at=if(lead.uc_is_demo=1, e.creation, null),
            e.verified_by=if(lead.uc_is_demo=1, e.owner, null)
        where e.mapping_status='Verified' and coalesce(e.verification_evidence, '')=''
    """)
