"""Authenticated developer reference."""
import frappe

from university_communications.api_contract import openapi
from university_communications.permissions import require_manager


@frappe.whitelist(methods=["GET"])
def contract():
    require_manager()
    return openapi()
