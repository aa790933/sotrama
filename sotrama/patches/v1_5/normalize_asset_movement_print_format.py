"""Remove the duplicate E.LOG.03 code from the Asset Movement print format."""

import frappe


def execute():
    old_name = "E.LOG.03 Asset Movement Voucher"
    new_name = "Asset Movement Voucher"

    if not frappe.db.exists("Print Format", old_name):
        return

    old_format = frappe.db.get_value(
        "Print Format", old_name, ["standard", "custom_format"], as_dict=True
    )
    if not old_format or old_format.standard != "Yes" or old_format.custom_format:
        frappe.logger().warning(
            "Preserving customized legacy Print Format %s during Sotrama cleanup.", old_name
        )
        return

    if frappe.db.exists("Print Format", new_name):
        new_format = frappe.db.get_value(
            "Print Format", new_name, ["standard", "custom_format"], as_dict=True
        )
        if not new_format or new_format.standard != "Yes" or new_format.custom_format:
            frappe.logger().warning(
                "Preserving customized replacement Print Format %s; legacy format %s was not removed.",
                new_name,
                old_name,
            )
            return
        frappe.delete_doc("Print Format", old_name, force=True, ignore_permissions=True)
    else:
        frappe.rename_doc("Print Format", old_name, new_name, force=True)

    if frappe.db.exists("Print Format", new_name):
        print_format = frappe.get_doc("Print Format", new_name)
        if print_format.doc_type != "Asset Movement":
            print_format.doc_type = "Asset Movement"
            print_format.save(ignore_permissions=True)

    frappe.clear_cache()
