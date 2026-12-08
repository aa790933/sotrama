from __future__ import annotations

import re

import frappe
from frappe import _
from frappe.model.document import Document

from sotrama.roles import SOTRAMA_SETTINGS_ROLES


class SotramaSettings(Document):
    def validate(self):
        seen_keys = set()
        seen_references = set()

        for row in self.get("print_templates", []):
            if not row.company or not frappe.db.exists("Company", row.company):
                frappe.throw(_("Select a valid company for each print template."))

            key = (row.document_key or "").strip()
            if not re.fullmatch(r"[a-z][a-z0-9_]*", key):
                frappe.throw(_("Template Key must use lowercase letters, numbers, and underscores."))

            key_identity = (row.company, key)
            if key_identity in seen_keys:
                frappe.throw(_("Template Key {0} is duplicated for company {1}.").format(key, row.company))
            seen_keys.add(key_identity)

            reference = (row.document_reference or "").strip()
            if reference:
                reference_identity = (row.company, reference.casefold())
                if reference_identity in seen_references:
                    frappe.throw(
                        _("Document Reference {0} is duplicated for company {1}.").format(reference, row.company)
                    )
                seen_references.add(reference_identity)

            if row.status != "Active":
                continue

            if not reference or not row.target_type or not row.target_name or not row.applies_to_doctype:
                frappe.throw(_("Active print templates require a reference, target, and applicable DocType."))

            if not frappe.db.exists("DocType", row.applies_to_doctype):
                frappe.throw(_("Applicable DocType {0} does not exist.").format(row.applies_to_doctype))

            if row.target_type == "Print Format":
                target = frappe.db.get_value(
                    "Print Format",
                    row.target_name,
                    ["doc_type", "print_format_for", "print_format_builder_beta", "standard", "custom_format"],
                    as_dict=True,
                )
                if (
                    not target
                    or target.doc_type != row.applies_to_doctype
                    or target.print_format_for != "DocType"
                    or not target.print_format_builder_beta
                    or target.standard != "Yes"
                    or target.custom_format
                ):
                    frappe.throw(_("The selected target must be a standard Builder Beta Print Format for {0}.").format(row.applies_to_doctype))
            elif row.target_type == "Report":
                target = frappe.db.get_value(
                    "Report",
                    row.target_name,
                    ["ref_doctype", "report_type", "is_standard"],
                    as_dict=True,
                )
                if (
                    not target
                    or target.ref_doctype != row.applies_to_doctype
                    or target.report_type != "Script Report"
                    or target.is_standard != "Yes"
                ):
                    frappe.throw(_("The selected target must be a standard Script Report based on {0}.").format(row.applies_to_doctype))
            else:
                frappe.throw(_("Unsupported print template target type."))

    def on_update(self):
        before = self.get_doc_before_save()
        if not before or before.enable_algerian_company_fields != self.enable_algerian_company_fields:
            from sotrama.setup.company import sync_company_fields

            sync_company_fields()


@frappe.whitelist(methods=["POST"])
def create_missing_public_works_designations():
    """Explicitly add missing BTPH job titles from the Settings form."""
    frappe.only_for(SOTRAMA_SETTINGS_ROLES)
    frappe.has_permission("Designation", "create", throw=True)

    from sotrama.setup import ensure_public_works_designations

    created = ensure_public_works_designations()
    if created:
        frappe.msgprint(
            _("Created {0} missing BTPH job-title records in Frappe HR.").format(
                len(created)
            ),
            title=_("BTPH Job Titles Created"),
            indicator="green",
        )
    else:
        frappe.msgprint(
            _(
                "All BTPH job titles in the catalogue already exist. No records were changed."
            ),
            title=_("No Missing Job Titles"),
            indicator="blue",
        )

    return {"created_count": len(created), "created": created}
