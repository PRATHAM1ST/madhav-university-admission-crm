"""Personal settings for the admissions lead workspace."""
import json

import frappe
from frappe.defaults import get_user_default, set_user_default

from university_communications.permissions import require_staff

KEY = "uc_dock_layout_v1"
PANELS = {"applicant", "whatsapp", "calling", "sms", "activity", "notes", "tasks", "reference"}


@frappe.whitelist()
def load_layout():
    require_staff()
    saved = get_user_default(KEY)
    return json.loads(saved) if saved else None


@frappe.whitelist(methods=["POST"])
def save_layout(layout):
    require_staff()
    layout = frappe.parse_json(layout) if isinstance(layout, str) else layout
    if not isinstance(layout, dict) or len(json.dumps(layout)) > 16000:
        frappe.throw("Invalid workspace layout.")
    grid = layout.get("grid")
    panels = layout.get("panels")
    if not isinstance(grid, dict) or not isinstance(panels, dict) or not set(panels) <= PANELS:
        frappe.throw("Invalid workspace panels.")
    for key, panel in panels.items():
        if not isinstance(panel, dict) or panel.get("id") != key or panel.get("contentComponent") != "LeadPanel" or panel.get("params"):
            frappe.throw("Invalid workspace panel configuration.")
    set_user_default(KEY, json.dumps(layout))
    return {"saved": True}
