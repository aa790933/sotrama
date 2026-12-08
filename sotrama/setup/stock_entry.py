"""Sotrama's small, optional Stock Entry handover fields."""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

STOCK_ENTRY_FIELD_MARKER = "Managed by Sotrama — Stock Entry document details."


def get_stock_entry_document_fields():
    """Return the optional handover fields used by Sotrama's stock vouchers."""
    return {
        "Stock Entry": [
            {
                "fieldname": "sotrama_document_details_section",
                "fieldtype": "Section Break",
                "label": "Sotrama Document Details",
                "module": "Custom",
                "insert_after": "company",
                "depends_on": "eval:doc.purpose == 'Material Receipt' || doc.purpose == 'Material Issue' || doc.purpose == 'Material Transfer'",
                "description": STOCK_ENTRY_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_depositor_name",
                "fieldtype": "Data",
                "label": "Depositor Name",
                "module": "Custom",
                "insert_after": "sotrama_document_details_section",
                "depends_on": "eval:doc.purpose == 'Material Receipt'",
                "description": STOCK_ENTRY_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_depositor_function",
                "fieldtype": "Data",
                "label": "Depositor Function",
                "module": "Custom",
                "insert_after": "sotrama_depositor_name",
                "depends_on": "eval:doc.purpose == 'Material Receipt'",
                "description": STOCK_ENTRY_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_recipient_name",
                "fieldtype": "Data",
                "label": "Recipient Name",
                "module": "Custom",
                "insert_after": "sotrama_depositor_function",
                "depends_on": "eval:doc.purpose == 'Material Issue' || doc.purpose == 'Material Transfer'",
                "description": STOCK_ENTRY_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_recipient_function",
                "fieldtype": "Data",
                "label": "Recipient Function",
                "module": "Custom",
                "insert_after": "sotrama_recipient_name",
                "depends_on": "eval:doc.purpose == 'Material Issue' || doc.purpose == 'Material Transfer'",
                "description": STOCK_ENTRY_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_storekeeper_name",
                "fieldtype": "Data",
                "label": "Storekeeper Name",
                "module": "Custom",
                "insert_after": "sotrama_recipient_function",
                "depends_on": "eval:doc.purpose == 'Material Receipt' || doc.purpose == 'Material Issue' || doc.purpose == 'Material Transfer'",
                "description": STOCK_ENTRY_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_storekeeper_function",
                "fieldtype": "Data",
                "label": "Storekeeper Function",
                "module": "Custom",
                "insert_after": "sotrama_storekeeper_name",
                "depends_on": "eval:doc.purpose == 'Material Receipt' || doc.purpose == 'Material Issue' || doc.purpose == 'Material Transfer'",
                "description": STOCK_ENTRY_FIELD_MARKER,
            },
        ]
    }


def ensure_stock_entry_document_fields():
    """Create only missing fields and refuse to take ownership of site fields."""
    if not frappe.db.exists("DocType", "Stock Entry"):
        return 0

    definitions = get_stock_entry_document_fields()
    fields = definitions["Stock Entry"]
    missing = []

    for definition in fields:
        existing = frappe.db.get_value(
            "Custom Field",
            {"dt": "Stock Entry", "fieldname": definition["fieldname"]},
            ["name", "fieldtype", "module", "is_system_generated", "description"],
            as_dict=True,
        )
        if not existing:
            missing.append(definition)
            continue

        owned = (
            existing.fieldtype == definition["fieldtype"]
            and existing.module in ("Sotrama", "Custom")
            and existing.is_system_generated
            and STOCK_ENTRY_FIELD_MARKER in (existing.description or "")
        )
        if not owned:
            frappe.throw(
                frappe._(
                    "Stock Entry field {0} already exists but is not owned by Sotrama. "
                    "Rename or review the existing field before enabling Sotrama stock vouchers."
                ).format(definition["fieldname"]),
                title=frappe._("Existing Stock Entry field needs review"),
            )

    if missing:
        create_custom_fields({"Stock Entry": missing}, update=False)
        frappe.clear_cache(doctype="Stock Entry")

    return len(missing)
