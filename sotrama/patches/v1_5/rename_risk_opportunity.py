"""Rename ISO Risk Opportunity to Risk Opportunity (post-model-sync).

This patch handles the safe renaming of the DocType, Workflow, and Print Format
from the ISO-prefixed names to the generic business concept names.
It uses frappe.rename_doc() which atomically handles:
- DocType table rename (tabISO Risk Opportunity -> tabRisk Opportunity)
- Workflow document_type reference update
- Print Format doc_type reference update
- Custom fields, property setters, report links
- All child table references

Run AFTER model sync so the new DocType schema exists.
"""

import frappe


def execute():
    """Execute the renaming migration."""
    # Define the rename mappings
    renames = [
        # (doctype, old_name, new_name)
        ("DocType", "ISO Risk Opportunity", "Risk Opportunity"),
        ("Workflow", "ISO Risk Opportunity Workflow", "Risk Opportunity Workflow"),
        ("Print Format", "ISO Risk Register Entry", "Risk Register Entry"),
    ]

    for doctype, old_name, new_name in renames:
        if frappe.db.exists(doctype, old_name):
            if not frappe.db.exists(doctype, new_name):
                frappe.rename_doc(doctype, old_name, new_name, force=True)
                frappe.logger().info(f"Renamed {doctype}: {old_name} -> {new_name}")
            else:
                frappe.logger().info(
                    f"{doctype} {new_name} already exists, skipping rename of {old_name}"
                )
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
    if frappe.db.exists("Print Format", "Risk Register Entry"):
        pf = frappe.get_doc("Print Format", "Risk Register Entry")
        if pf.doc_type != "Risk Opportunity":
            pf.doc_type = "Risk Opportunity"
            pf.save(ignore_permissions=True)
            frappe.logger().info(
                "Updated Print Format doc_type to 'Risk Opportunity'"
            )

    # Clear cache to ensure renamed entities are picked up
    frappe.clear_cache()