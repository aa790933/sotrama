frappe.query_reports["Risk and Opportunity Register"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			get_query() {
				return {
					query: "sotrama.tp.report.risk_and_opportunity_register.risk_and_opportunity_register.search_risk_opportunity_companies",
				};
			},
		},
		{
			fieldname: "status",
			label: __("Status"),
			fieldtype: "Select",
			options: "\nDraft\nUnder Review\nApproved\nIn Progress\nClosed",
		},
		{
			fieldname: "risk_type",
			label: __("Risk / Opportunity Type"),
			fieldtype: "Select",
			options: "\nRisk\nOpportunity",
		},
		{
			fieldname: "process_reference",
			label: __("Process"),
			fieldtype: "Link",
			options: "Quality Procedure",
		},
		{
			fieldname: "evaluation",
			label: __("Priority"),
			fieldtype: "Select",
			options: "\nCritical\nImportant\nModerate",
		},
		{
			fieldname: "responsible",
			label: __("Responsible Role"),
			fieldtype: "Select",
			options: "\nMaintenance Manager\nFleet Manager\nProcurement Manager\nHR Manager\nMaintenance Manager & Fleet Manager\nAll Managers",
		},
		{
			fieldname: "deadline_from",
			label: __("Deadline From"),
			fieldtype: "Date",
		},
		{
			fieldname: "deadline_to",
			label: __("Deadline To"),
			fieldtype: "Date",
		},
	],
};
