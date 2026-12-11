import frappe
from frappe import _
from frappe.utils import strip_html_tags


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_risk_opportunity_companies(
    doctype, txt, searchfield, start, page_len, filters=None
):
    """Suggest only Companies represented by Risk records the caller can read."""
    if doctype != "Company":
        frappe.throw(
            _("This lookup is available only for Company filters."),
            frappe.PermissionError,
        )
    frappe.has_permission("Risk Opportunity", "read", throw=True)

    rows = frappe.get_list(
        "Risk Opportunity",
        fields=["company"],
        filters=[["company", "like", f"%{txt or ''}%"]],
        group_by="company",
        order_by="company asc",
        offset=max(int(start or 0), 0),
        limit=min(max(int(page_len or 20), 1), 50),
    )
    return [[row.company] for row in rows if row.company]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = []
	for fieldname in (
		"company",
		"status",
		"evaluation",
		"responsible",
		"risk_type",
		"process_reference",
	):
		if filters.get(fieldname):
			conditions.append([fieldname, "=", filters[fieldname]])
	if filters.get("deadline_from"):
		conditions.append(["deadline", ">=", filters.deadline_from])
	if filters.get("deadline_to"):
		conditions.append(["deadline", "<=", filters.deadline_to])

	columns = [
		{"label": _("Risk / Opportunity"), "fieldname": "name", "fieldtype": "Link", "options": "Risk Opportunity", "width": 150},
		{"label": _("Company"), "fieldname": "company", "fieldtype": "Link", "options": "Company", "width": 120},
		{"label": _("Risk / Opportunity Type"), "fieldname": "risk_type", "fieldtype": "Data", "width": 110},
		{"label": _("Process"), "fieldname": "process_reference", "fieldtype": "Link", "options": "Quality Procedure", "width": 140},
		{"label": _("Risk / Opportunity Description"), "fieldname": "risk_description", "fieldtype": "Data", "width": 240},
		{"label": _("Probability"), "fieldname": "probability", "fieldtype": "Data", "width": 100},
		{"label": _("Impact"), "fieldname": "impact", "fieldtype": "Data", "width": 100},
		{"label": _("Inherent Risk Score"), "fieldname": "inherent_risk_score", "fieldtype": "Int", "width": 90},
		{"label": _("Priority"), "fieldname": "evaluation", "fieldtype": "Data", "width": 90},
		{"label": _("Responsible Role"), "fieldname": "responsible", "fieldtype": "Data", "width": 150},
		{"label": _("Target Date"), "fieldname": "deadline", "fieldtype": "Date", "width": 100},
		{"label": _("Response Strategy"), "fieldname": "risk_response", "fieldtype": "Data", "width": 120},
		{"label": _("Action Plan"), "fieldname": "action_plan", "fieldtype": "Data", "width": 220},
		{"label": _("Evidence Record"), "fieldname": "evidence_record", "fieldtype": "Data", "width": 180},
		{"label": _("Residual Probability"), "fieldname": "residual_probability", "fieldtype": "Data", "width": 110},
		{"label": _("Residual Impact"), "fieldname": "residual_impact", "fieldtype": "Data", "width": 100},
		{"label": _("Residual Risk Score"), "fieldname": "residual_risk_score", "fieldtype": "Int", "width": 100},
		{"label": _("Action Effectiveness"), "fieldname": "action_effectiveness", "fieldtype": "Data", "width": 130},
		{"label": _("Review Date"), "fieldname": "review_date", "fieldtype": "Date", "width": 100},
		{"label": _("Review Notes"), "fieldname": "review_notes", "fieldtype": "Data", "width": 180},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 100},
	]

	rows = frappe.get_list(
		"Risk Opportunity",
		filters=conditions,
		fields=[
			"name",
			"company",
			"risk_type",
			"process_reference",
			"risk_description",
			"probability",
			"impact",
			"inherent_risk_score",
			"evaluation",
			"responsible",
			"deadline",
			"risk_response",
			"action_plan",
			"evidence_record",
			"residual_probability",
			"residual_impact",
			"residual_risk_score",
			"action_effectiveness",
			"review_date",
			"review_notes",
			"status",
		],
		order_by="deadline asc, modified desc",
		limit=0,
	)
	for row in rows:
		for fieldname in (
			"risk_description",
			"action_plan",
			"evidence_record",
			"review_notes",
		):
			row[fieldname] = strip_html_tags(row.get(fieldname) or "")

	return columns, rows
