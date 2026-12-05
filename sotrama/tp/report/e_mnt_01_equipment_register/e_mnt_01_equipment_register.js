frappe.query_reports["E.MNT.01 Equipment Register"] = {
    filters: [{
        fieldname: "company",
        label: __("Company"),
        fieldtype: "Link",
        options: "Company",
        get_query() {
            return { query: "sotrama.tp.settings.search_fleet_report_companies" };
        },
    }],
};
