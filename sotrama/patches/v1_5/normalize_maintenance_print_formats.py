"""Remove superseded single-record formats after their reports and form sync."""

import frappe

REPORT_REPLACEMENTS = (
	("E.MNT.01 Equipment Register", "E.MNT.01 Equipment Register", "Fleet Vehicle"),
	("E.MNT.02 Preventive Maintenance Summary", "E.MNT.02 Preventive Maintenance Summary", "Fleet Maintenance Plan"),
	("E.MNT.04 Equipment History", "E.MNT.04 Equipment History", "Fleet Vehicle"),
)

PRINT_FORMAT_REPLACEMENTS = (
	("E.MNT.03 - Fiche d'intervention de maintenance", "E.MNT.03 Maintenance Job Card", "Maintenance Job Card"),
	("Maintenance Job Card Report", "E.MNT.03 Maintenance Job Card", "Maintenance Job Card"),
)


def _is_standard_report(name, ref_doctype):
	report = frappe.db.get_value(
		"Report", name, ["report_type", "is_standard", "ref_doctype"], as_dict=True
	)
	return bool(
		report
		and report.report_type == "Script Report"
		and report.is_standard == "Yes"
		and report.ref_doctype == ref_doctype
	)


def _is_builder_beta_format(name, doc_type):
	print_format = frappe.db.get_value(
		"Print Format",
		name,
		["standard", "custom_format", "print_format_builder_beta", "doc_type"],
		as_dict=True,
	)
	return bool(
		print_format
		and print_format.standard == "Yes"
		and not print_format.custom_format
		and print_format.print_format_builder_beta
		and print_format.doc_type == doc_type
	)


def _delete_superseded_format(old_name, replacement_exists):
	if not frappe.db.exists("Print Format", old_name) or not replacement_exists:
		return False

	old_format = frappe.db.get_value(
		"Print Format", old_name, ["standard", "custom_format"], as_dict=True
	)
	if not old_format or old_format.standard != "Yes" or old_format.custom_format:
		frappe.logger().warning(
			"Preserving customized legacy Print Format %s during Sotrama cleanup.", old_name
		)
		return False

	frappe.delete_doc("Print Format", old_name, force=True, ignore_permissions=True)
	return True


def execute():
	deleted = False
	for old_name, report_name, ref_doctype in REPORT_REPLACEMENTS:
		deleted |= _delete_superseded_format(
			old_name, _is_standard_report(report_name, ref_doctype)
		)

	for old_name, print_format_name, doc_type in PRINT_FORMAT_REPLACEMENTS:
		deleted |= _delete_superseded_format(
			old_name, _is_builder_beta_format(print_format_name, doc_type)
		)

	if deleted:
		frappe.clear_cache()
