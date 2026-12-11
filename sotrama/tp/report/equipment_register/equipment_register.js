frappe.query_reports["Equipment Register"] = {
    filters: [{
        fieldname: "company",
        label: __("Company"),
        fieldtype: "Link",
        options: "Company",
        default: frappe.defaults.get_user_default("Company"),
        get_query() {
            return { query: "sotrama.tp.settings.search_fleet_report_companies" };
        },
    }],
};
