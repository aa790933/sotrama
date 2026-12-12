frappe.query_reports["Fleet Cost Analysis"] = {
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
                const filters = [
                    ["docstatus", "=", 1],
                    ["vehicle_status", "not in", ["Retired", "Scrapped"]],
                ];
                if (company) filters.push(["company", "=", company]);
                return { filters };
            },
        },
        {
            fieldname: "from_date",
            label: __("From Date"),
            fieldtype: "Date",
            default: frappe.datetime.add_months(frappe.datetime.get_today(), -12),
        },
        {
            fieldname: "to_date",
            label: __("To Date"),
            fieldtype: "Date",
            default: frappe.datetime.get_today(),
        },
    ],
    get_chart_data(_columns, result) {
        const currencies = new Set(
            (result || []).map((row) => row.currency).filter(Boolean),
        );
        if (currencies.size !== 1) return undefined;
        return {
            data: {
                labels: result.map((row) => row.license_plate || row.vehicle),
                datasets: [
                    {
                        name: __("Total Cost"),
                        values: result.map((row) => row.total_cost || 0),
                    },
                ],
            },
            type: "bar",
            fieldtype: "Currency",
            options: [...currencies][0],
        };
    },
};
