import json
from pathlib import Path
import frappe
from frappe.sessions import get_csrf_token
from university_communications.permissions import require_staff

no_cache = 1


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=/admissions"
        raise frappe.Redirect
    require_staff()
    context.csrf_token = get_csrf_token()
    context.no_cache = 1
    assets = Path(frappe.get_app_path("university_communications", "public", "admissions"))
    manifest = assets / "manifest.json"
    try:
        context.entry_file = json.loads(manifest.read_text(encoding="utf-8"))["src/main.js"]["file"]
        context.asset_version = manifest.stat().st_mtime_ns
    except (OSError, ValueError, KeyError):
        context.entry_file = None
