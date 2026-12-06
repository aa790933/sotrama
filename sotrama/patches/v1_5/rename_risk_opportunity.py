"""Normalize Risk Opportunity and its record print format (post-model-sync).

This patch handles the renaming of the DocType, Workflow, and Print Format
from the ISO-prefixed names to the generic business concept names. E.MNG.11 is
reserved for the Risk and Opportunity Register report, not the single-record format.
It uses frappe.rename_doc() which atomically handles:
- DocType table rename (tabISO Risk Opportunity -> tabRisk Opportunity)
- Workflow document_type reference update
- Print Format doc_type reference update
- Custom fields, property setters, report links
- All child table references

Run AFTER model sync so the new DocType schema exists.
"""

import frappe
from frappe import _


def _is_standard_print_format(name):
    print_format = frappe.db.get_value(
        "Print Format", name, ["standard", "custom_format"], as_dict=True
    )
    return bool(
        print_format
        and print_format.standard == "Yes"
        and not print_format.custom_format
    )


def execute():
    """Execute the renaming migration."""
    # Define the rename mappings
    renames = [
        # (doctype, old_name, new_name)
        ("DocType", "ISO Risk Opportunity", "Risk Opportunity"),
        ("Workflow", "ISO Risk Opportunity Workflow", "Risk Opportunity Workflow"),
        ("Print Format", "ISO Risk Register Entry", "Risk Opportunity Record"),
        ("Print Format", "Risk Register Entry", "Risk Opportunity Record"),
        ("Print Format", "E.MNG.11 Risk Opportunity Record", "Risk Opportunity Record"),
    ]

    for doctype, old_name, new_name in renames:
        if frappe.db.exists(doctype, old_name):
            if doctype == "Print Format":
                if not _is_standard_print_format(old_name):
                    frappe.logger().warning(
                        "Preserving customized legacy Print Format %s during Risk Opportunity cleanup.",
                        old_name,
                    )
                    continue
                if frappe.db.exists(doctype, new_name) and not _is_standard_print_format(
                    new_name
                ):
                    frappe.logger().warning(
                        "Preserving customized replacement Print Format %s; legacy format %s was not removed.",
                        new_name,
                        old_name,
                    )
                    continue

            if not frappe.db.exists(doctype, new_name):
                frappe.rename_doc(doctype, old_name, new_name, force=True)
                frappe.logger().info(f"Renamed {doctype}: {old_name} -> {new_name}")
            else:
                if doctype == "DocType" and frappe.db.table_exists(old_name):
                    legacy_count = frappe.db.count(old_name)
                    if legacy_count:
                        frappe.throw(
                            _(
                                "Cannot remove legacy DocType {0}: it still contains {1} records. "
                                "Export and reconcile these records with {2} before retrying the upgrade."
                            ).format(old_name, legacy_count, new_name)
                        )
                frappe.delete_doc(doctype, old_name, force=True, ignore_permissions=True)
                frappe.logger().info(f"Removed superseded {doctype}: {old_name}")
        else:
            frappe.logger().info(
                f"{doctype} {old_name} does not exist, skipping"
            )

    # Ensure the Workflow document_type is correct after rename
    if frappe.db.exists("Workflow", "Risk Opportunity Workflow"):
        workflow = frappe.get_doc("Workflow", "Risk Opportunity Workflow")
        if workflow.document_type != "Risk Opportunity":
            workflow.document_type = "Risk Opportunity"
            workflow.save(ignore_permissions=True)
            frappe.logger().info(
                "Updated Workflow document_type to 'Risk Opportunity'"
            )

    # Ensure the Print Format doc_type is correct after rename
    if frappe.db.exists("Print Format", "Risk Opportunity Record"):
        if _is_standard_print_format("Risk Opportunity Record"):
            pf = frappe.get_doc("Print Format", "Risk Opportunity Record")
            if pf.doc_type != "Risk Opportunity":
                pf.doc_type = "Risk Opportunity"
                pf.save(ignore_permissions=True)
                frappe.logger().info(
                    "Updated Print Format doc_type to 'Risk Opportunity'"
                )
        else:
            frappe.logger().warning(
                "Preserving customized replacement Print Format Risk Opportunity Record."
            )

    # Clear cache to ensure renamed entities are picked up
    frappe.clear_cache()
