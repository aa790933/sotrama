"""Small extensions to ERPNext Quality Management's existing process records."""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

QUALITY_PROCESS_FIELD_MARKER = "Managed by Sotrama — Quality Process Profile."


def get_quality_procedure_profile_fields():
    """Return optional process-profile fields without creating a parallel process DocType."""
    return {
        "Quality Procedure": [
            {
                "fieldname": "sotrama_company",
                "fieldtype": "Link",
                "label": "Company",
                "options": "Company",
                "module": "Custom",
                "insert_after": "quality_procedure_name",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_profile_section",
                "fieldtype": "Section Break",
                "label": "Process Profile",
                "module": "Custom",
                "insert_after": "process_owner_full_name",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_purpose",
                "fieldtype": "Small Text",
                "label": "Process Purpose",
                "module": "Custom",
                "insert_after": "sotrama_process_profile_section",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_scope",
                "fieldtype": "Small Text",
                "label": "Process Scope",
                "module": "Custom",
                "insert_after": "sotrama_process_purpose",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_interfaces",
                "fieldtype": "Small Text",
                "label": "Upstream Interfaces",
                "module": "Custom",
                "insert_after": "sotrama_process_scope",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_downstream_interfaces",
                "fieldtype": "Small Text",
                "label": "Downstream Interfaces",
                "module": "Custom",
                "insert_after": "sotrama_process_interfaces",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_profile_column_break",
                "fieldtype": "Column Break",
                "module": "Custom",
                "insert_after": "sotrama_process_downstream_interfaces",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_resources",
                "fieldtype": "Small Text",
                "label": "Process Resources",
                "module": "Custom",
                "insert_after": "sotrama_process_profile_column_break",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_inputs",
                "fieldtype": "Small Text",
                "label": "Process Inputs",
                "module": "Custom",
                "insert_after": "sotrama_process_resources",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_outputs",
                "fieldtype": "Small Text",
                "label": "Process Outputs",
                "module": "Custom",
                "insert_after": "sotrama_process_inputs",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_documented_information",
                "fieldtype": "Small Text",
                "label": "Documented Information",
                "module": "Custom",
                "insert_after": "sotrama_process_outputs",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_process_references",
                "fieldtype": "Small Text",
                "label": "Reference Documents",
                "module": "Custom",
                "insert_after": "sotrama_process_documented_information",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
        ],
        "Quality Procedure Process": [
            {
                "fieldname": "sotrama_responsible_function",
                "fieldtype": "Data",
                "label": "Responsible Function",
                "module": "Custom",
                "insert_after": "procedure",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
            {
                "fieldname": "sotrama_related_documents",
                "fieldtype": "Small Text",
                "label": "Related Documents",
                "module": "Custom",
                "insert_after": "sotrama_responsible_function",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
        ],
        "Quality Goal": [
            {
                "fieldname": "sotrama_company",
                "fieldtype": "Link",
                "label": "Company",
                "options": "Company",
                "module": "Custom",
                "insert_after": "procedure",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
        ],
        "Quality Goal Objective": [
            {
                "fieldname": "sotrama_formula",
                "fieldtype": "Small Text",
                "label": "Calculation Formula",
                "module": "Custom",
                "insert_after": "target",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
        ],
        "Quality Review": [
            {
                "fieldname": "sotrama_company",
                "fieldtype": "Link",
                "label": "Company",
                "options": "Company",
                "module": "Custom",
                "insert_after": "goal",
                "read_only": 1,
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
        ],
        "Quality Review Objective": [
            {
                "fieldname": "sotrama_actual_value",
                "fieldtype": "Float",
                "label": "Actual Value",
                "module": "Custom",
                "insert_after": "target",
                "description": QUALITY_PROCESS_FIELD_MARKER,
            },
        ],
    }


def ensure_quality_procedure_profile_fields():
    """Create only missing fields; refuse to take over another app's Custom Fields."""
    created = 0
    for doctype, fields in get_quality_procedure_profile_fields().items():
        if not frappe.db.exists("DocType", doctype):
            continue

        missing = []
        for definition in fields:
            existing = frappe.db.get_value(
                "Custom Field",
                {"dt": doctype, "fieldname": definition["fieldname"]},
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
                and QUALITY_PROCESS_FIELD_MARKER in (existing.description or "")
            )
            if not owned:
                frappe.throw(
                    frappe._(
                        "Quality Management field {0}.{1} already exists but is not owned by Sotrama. "
                        "Rename or review the existing field before enabling the Sotrama process profile."
                    ).format(doctype, definition["fieldname"]),
                    title=frappe._("Existing Quality Management field needs review"),
                )

        if missing:
            create_custom_fields({doctype: missing}, update=False)
            frappe.clear_cache(doctype=doctype)
            created += len(missing)

    _backfill_quality_company_scope()
    return created


def _backfill_quality_company_scope() -> None:
    """Backfill company only where an existing linked process/goal already defines it."""
    if not frappe.db.table_exists("Quality Procedure") or not frappe.db.has_column(
        "Quality Procedure", "sotrama_company"
    ):
        return
    if frappe.db.table_exists("Quality Goal") and frappe.db.has_column("Quality Goal", "sotrama_company"):
        frappe.db.sql(
            """UPDATE `tabQuality Goal` goal
               INNER JOIN `tabQuality Procedure` qp
                   ON qp.name = goal.procedure
               SET goal.sotrama_company = qp.sotrama_company
               WHERE IFNULL(goal.sotrama_company, '') = ''
                 AND IFNULL(qp.sotrama_company, '') != ''"""
        )
    if (
        frappe.db.table_exists("Quality Review")
        and frappe.db.has_column("Quality Review", "sotrama_company")
        and frappe.db.table_exists("Quality Goal")
    ):
        frappe.db.sql(
            """UPDATE `tabQuality Review` review
               INNER JOIN `tabQuality Goal` goal ON goal.name = review.goal
               SET review.sotrama_company = goal.sotrama_company
               WHERE IFNULL(review.sotrama_company, '') = ''
                 AND IFNULL(goal.sotrama_company, '') != ''"""
        )


def validate_quality_procedure_company(doc, method=None) -> None:
    """Keep nested Quality Procedures inside one company or explicitly shared."""
    from sotrama.tp.settings import validate_company_access

    if doc.sotrama_company:
        validate_company_access(doc.sotrama_company, "Quality Procedure")
    if doc.parent_quality_procedure:
        parent_company = frappe.db.get_value(
            "Quality Procedure", doc.parent_quality_procedure, "sotrama_company"
        )
        if parent_company and doc.sotrama_company and parent_company != doc.sotrama_company:
            frappe.throw(_("A nested Quality Procedure must belong to the same Company as its parent."))
        if parent_company and not doc.sotrama_company:
            doc.sotrama_company = parent_company
    for row in doc.get("processes", []):
        if row.procedure:
            linked_company = frappe.db.get_value("Quality Procedure", row.procedure, "sotrama_company")
            if linked_company and doc.sotrama_company and linked_company != doc.sotrama_company:
                frappe.throw(_("A linked sub-process must belong to the same Company as this Quality Procedure."))


def validate_quality_goal_company(doc, method=None) -> None:
    """Scope standard Quality Goals to their linked Sotrama process when applicable."""
    from sotrama.tp.settings import validate_company_access

    if doc.procedure:
        procedure_company = frappe.db.get_value(
            "Quality Procedure", doc.procedure, "sotrama_company"
        )
        if procedure_company:
            if doc.sotrama_company and doc.sotrama_company != procedure_company:
                frappe.throw(_("Quality Goal Company must match its Quality Procedure Company."))
            doc.sotrama_company = procedure_company
    if doc.sotrama_company:
        validate_company_access(doc.sotrama_company, "Quality Goal")


def validate_quality_review_company(doc, method=None) -> None:
    """Inherit company from the standard Quality Goal and reject cross-company reviews."""
    if not doc.goal:
        return
    goal_company = frappe.db.get_value("Quality Goal", doc.goal, "sotrama_company")
    if goal_company:
        if doc.sotrama_company and doc.sotrama_company != goal_company:
            frappe.throw(_("Quality Review Company must match its Quality Goal Company."))
        doc.sotrama_company = goal_company
    if doc.procedure:
        procedure_company = frappe.db.get_value(
            "Quality Procedure", doc.procedure, "sotrama_company"
        )
        if procedure_company and doc.sotrama_company and procedure_company != doc.sotrama_company:
            frappe.throw(_("Quality Review Procedure must belong to the same Company as its Quality Goal."))
