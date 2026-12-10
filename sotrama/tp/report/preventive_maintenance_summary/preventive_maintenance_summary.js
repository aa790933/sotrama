frappe.query_reports["Preventive Maintenance Summary"] = {
    filters: [
        {
            fieldname: "company",
            label: __("Company"),
            fieldtype: "Link",
            options: "Company",
            default: frappe.defaults.get_user_default("Company"),
            get_query() {
                return { query: "sotrama.tp.settings.search_fleet_report_companies" };
            },
            on_change(report) {
                report.set_filter_value("vehicle", "");
            },
        },
        {
            fieldname: "vehicle",
            label: __("Fleet Vehicle"),
            fieldtype: "Link",
            options: "Fleet Vehicle",
            get_query() {
                const company = frappe.query_report.get_filter_value("company");
                return { filters: company ? [["company", "=", company], ["docstatus", "=", 1]] : [["docstatus", "=", 1]] };
            },
        },
    ],
};
