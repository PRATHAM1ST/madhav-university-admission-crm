"""Guard the optional Frappe WhatsApp controller on demo sites."""

from frappe_whatsapp.frappe_whatsapp.doctype.whatsapp_account.whatsapp_account import WhatsAppAccount

from university_communications.demo import simulation_enabled
from university_communications.native import blocked_transport


class AdmissionsWhatsAppAccount(WhatsAppAccount):
    def get_password(self, fieldname="password", raise_exception=True):
        # Native sends and template operations read the token even for inactive accounts.
        if fieldname == "token" and simulation_enabled():
            blocked_transport()
        return super().get_password(fieldname, raise_exception)
