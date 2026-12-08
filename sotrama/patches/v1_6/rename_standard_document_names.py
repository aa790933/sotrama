"""Rename standard Report and Print Format records to semantic Frappe names.

This must run before model sync: the renamed source JSON files are imported
under their new names during the subsequent standard-document sync.
"""

from __future__ import annotations

import frappe

REPORT_RENAMES = (
    ("E.MNT.01 Equipment Register", "Equipment Register"),
    ("E.MNT.02 Preventive Maintenance Summary", "Preventive Maintenance Summary"),
    ("E.MNT.04 Equipment History", "Equipment History"),
    ("E.MNG.11 Risk and Opportunity Register", "Risk and Opportunity Register"),
)

PRINT_FORMAT_RENAMES = (
    ("E.LOG.01 Logistics Plan", "Logistics Plan"),
    ("E.LOG.02 Operational Task Record", "Operational Task Record"),
    ("E.LOG.03 Stock Transfer Voucher", "Stock Transfer Voucher"),
    ("E.LOG.04 Goods Receipt Voucher", "Legacy Supplier Receipt Print Format"),
    ("E.LOG.05 Material Issue Voucher", "Material Issue Voucher"),
    ("E.MNT.03 Maintenance Job Card", "Maintenance Job Card"),
)


def _rename_standard_report(old_name: str, new_name: str) -> None:
    if not frappe.db.exists("Report", old_name):
        return

    report = frappe.db.get_value(
        "Report", old_name, ["is_standard", "report_type"], as_dict=True
    )
    if not report or report.is_standard != "Yes" or report.report_type != "Script Report":
        return

    if frappe.db.exists("Report", new_name):
        frappe.throw(
            frappe._(
                "Cannot rename standard Report {0} to {1}: the target name already exists. "
                "Reconcile the existing records before migrating."
            ).format(old_name, new_name),
            title=frappe._("Report rename conflict"),
        )

    frappe.rename_doc(
        "Report",
        old_name,
        new_name,
        force=True,
        ignore_permissions=True,
        show_alert=False,
        rebuild_search=False,
    )
    frappe.db.set_value("Report", new_name, "report_name", new_name, update_modified=False)


def _rename_standard_print_format(old_name: str, new_name: str) -> None:
    if not frappe.db.exists("Print Format", old_name):
        return

    print_format = frappe.db.get_value(
        "Print Format",
        old_name,
        ["standard", "custom_format", "print_format_for"],
        as_dict=True,
    )
    if (
        not print_format
        or print_format.standard != "Yes"
        or print_format.custom_format
        or print_format.print_format_for != "DocType"
    ):
        return

    if frappe.db.exists("Print Format", new_name):
        frappe.throw(
            frappe._(
                "Cannot rename standard Print Format {0} to {1}: the target name already exists. "
                "Reconcile the existing records before migrating."
            ).format(old_name, new_name),
            title=frappe._("Print Format rename conflict"),
        )

    frappe.rename_doc(
        "Print Format",
        old_name,
        new_name,
        force=True,
        ignore_permissions=True,
        show_alert=False,
        rebuild_search=False,
    )
    if new_name == "Legacy Supplier Receipt Print Format":
        frappe.db.set_value("Print Format", new_name, "disabled", 1, update_modified=False)


def execute() -> None:
    """Rename only app-owned standard records; preserve user custom records."""
    for old_name, new_name in REPORT_RENAMES:
        _rename_standard_report(old_name, new_name)

    for old_name, new_name in PRINT_FORMAT_RENAMES:
        _rename_standard_print_format(old_name, new_name)

    frappe.clear_cache()
