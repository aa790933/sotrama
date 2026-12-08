"""Company-scoped metadata for Sotrama print templates."""

from __future__ import annotations

import json
from pathlib import Path

import frappe
from frappe import _
from frappe.utils import getdate, today

from sotrama.tp.settings import validate_company_access

PRINT_FORMAT_TEMPLATE_DOCTYPES = {
    "logistics_plan": "Fleet Logistics Plan",
    "operational_task_record": "Operational Task",
    "internal_request": "Internal Material Request",
    "tool_custody_voucher": "Tool Custody Voucher",
    "stock_transfer_voucher": "Stock Entry",
    "goods_receipt_voucher": "Stock Entry",
    "material_issue_voucher": "Stock Entry",
    "maintenance_job_card": "Maintenance Job Card",
    "equipment_register": "Equipment Register Printout",
    "preventive_maintenance_summary": "Preventive Maintenance Summary Printout",
    "equipment_history": "Equipment History Printout",
    "risk_opportunity_register": "Risk Opportunity Register Printout",
    "quality_process_sheet": "Quality Procedure",
    "quality_kpi_register": "Quality Goal",
}

PRINT_FORMAT_TEMPLATE_COMPANY_FIELDS = {
    "quality_process_sheet": "sotrama_company",
    "quality_kpi_register": "sotrama_company",
}

PRINT_FORMAT_TEMPLATE_PURPOSES = {
    "stock_transfer_voucher": "Material Transfer",
    "goods_receipt_voucher": "Material Receipt",
    "material_issue_voucher": "Material Issue",
}

REPORT_TEMPLATE_DOCTYPES = {
    "equipment_register": "Fleet Vehicle",
    "preventive_maintenance_summary": "Fleet Maintenance Plan",
    "equipment_history": "Fleet Vehicle",
    "risk_opportunity_register": "Risk Opportunity",
}


def _get_active_template(company: str, document_key: str, target_type: str):
    rows = frappe.get_all(
        "Sotrama Print Template",
        filters={
            "parent": "Sotrama Settings",
            "parenttype": "Sotrama Settings",
            "parentfield": "print_templates",
            "company": company,
            "document_key": document_key,
            "status": "Active",
            "target_type": target_type,
        },
        fields=[
            "document_reference",
            "title",
            "revision",
            "effective_from",
            "target_name",
            "applies_to_doctype",
        ],
        limit=2,
    )
    if len(rows) > 1:
        frappe.throw(
            _("More than one active print template is configured for {0}.").format(document_key),
            title=_("Print template configuration error"),
        )
    if not rows:
        return None

    metadata = frappe._dict(rows[0])
    if metadata.effective_from and getdate(metadata.effective_from) > getdate(today()):
        return None
    return metadata


def sotrama_document_metadata(doc, document_key: str):
    """Return metadata only for an allowed, readable parent document and company."""
    expected_doctype = PRINT_FORMAT_TEMPLATE_DOCTYPES.get(document_key)
    if not expected_doctype or not getattr(doc, "doctype", None) or doc.doctype != expected_doctype:
        return None
    expected_purpose = PRINT_FORMAT_TEMPLATE_PURPOSES.get(document_key)
    if expected_purpose and doc.get("purpose") != expected_purpose:
        return None

    company = doc.get(PRINT_FORMAT_TEMPLATE_COMPANY_FIELDS.get(document_key, "company"))
    if not company or not doc.get("name"):
        return None

    frappe.has_permission(doc.doctype, "read", doc=doc, throw=True)
    validate_company_access(company, doc.doctype)

    metadata = _get_active_template(company, document_key, "Print Format")
    if not metadata or metadata.applies_to_doctype != doc.doctype:
        return None

    target = frappe.db.get_value(
        "Print Format",
        metadata.target_name,
        ["doc_type", "print_format_for", "print_format_builder_beta", "standard", "custom_format"],
        as_dict=True,
    )
    if (
        not target
        or target.doc_type != doc.doctype
        or target.print_format_for != "DocType"
        or not target.print_format_builder_beta
        or target.standard != "Yes"
        or target.custom_format
    ):
        return None

    return metadata


def sotrama_report_document_metadata(report_name: str, company: str, document_key: str):
    """Return report metadata only for a permitted standard Script Report and Company."""
    expected_doctype = REPORT_TEMPLATE_DOCTYPES.get(document_key)
    if not expected_doctype or not company:
        return None

    frappe.has_permission(expected_doctype, "report", throw=True)
    validate_company_access(company, expected_doctype)

    metadata = _get_active_template(company, document_key, "Report")
    if not metadata or metadata.applies_to_doctype != expected_doctype or metadata.target_name != report_name:
        return None

    target = frappe.db.get_value(
        "Report",
        report_name,
        ["ref_doctype", "report_type", "is_standard"],
        as_dict=True,
    )
    if (
        not target
        or target.ref_doctype != expected_doctype
        or target.report_type != "Script Report"
        or target.is_standard != "Yes"
    ):
        return None

    report = frappe.get_doc("Report", report_name)
    if not report.is_permitted():
        frappe.throw(
            _("You do not have access to Report {0}.").format(report_name),
            frappe.PermissionError,
        )

    return metadata


def _load_default_templates() -> list[dict]:
    path = Path(__file__).with_name("print_template_defaults.json")
    return json.loads(path.read_text(encoding="utf-8"))


def ensure_print_templates_for_company(company: str) -> int:
    """Insert missing defaults without overwriting company-maintained settings."""
    if not company or not frappe.db.exists("Company", company):
        return 0
    if not frappe.db.exists("DocType", "Sotrama Print Template"):
        return 0

    if frappe.db.exists("Sotrama Settings", "Sotrama Settings"):
        settings = frappe.get_doc("Sotrama Settings", "Sotrama Settings")
        is_new = False
    else:
        settings = frappe.get_doc({"doctype": "Sotrama Settings"})
        is_new = True

    existing_keys = {
        (row.company, row.document_key)
        for row in settings.get("print_templates", [])
    }
    added = 0
    for default in _load_default_templates():
        key = default["document_key"]
        if (company, key) in existing_keys:
            continue

        row = {**default, "company": company}
        if row.get("status") == "Active" and (
            not row.get("target_type")
            or not row.get("target_name")
            or not frappe.db.exists(row["target_type"], row["target_name"])
        ):
            row.update(
                {
                    "status": "Planned",
                    "target_type": None,
                    "target_name": None,
                    "applies_to_doctype": None,
                }
            )
        settings.append("print_templates", row)
        existing_keys.add((company, key))
        added += 1

    if added:
        if is_new:
            settings.insert(ignore_permissions=True)
        else:
            settings.save(ignore_permissions=True)
    return added


def ensure_print_templates_for_existing_companies() -> int:
    """Seed print-template defaults for existing companies during installation or migration."""
    return sum(
        ensure_print_templates_for_company(company)
        for company in frappe.get_all("Company", pluck="name")
    )


def on_company_after_insert(doc, method=None) -> None:
    """Create company-specific document metadata defaults for newly added companies."""
    ensure_print_templates_for_company(doc.name)
