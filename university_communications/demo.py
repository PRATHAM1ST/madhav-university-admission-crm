"""Shared site gate for the network-free communication workflows."""
import frappe
from frappe.utils import cint


DISABLED = "Enable demo mode on this site to use simulated communications."


def simulation_enabled():
    return cint(frappe.conf.get("uc_demo_enabled")) == 1


def require_simulation():
    if not simulation_enabled():
        frappe.throw(DISABLED, frappe.PermissionError)
