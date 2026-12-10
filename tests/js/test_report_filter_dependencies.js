const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { runInNewContext } = require("node:vm");

const reports = {};
let selectedCompany = "COMPANY-A";
const context = {
    __: (value) => value,
    frappe: {
        query_reports: reports,
        query_report: {
            get_filter_value: () => selectedCompany,
        },
        defaults: {
            get_user_default: (key) => (key === "Company" ? "COMPANY-A" : null),
        },
        datetime: {
            add_months: (date, months) => `${date}:${months}`,
            get_today: () => "2026-11-23",
        },
    },
};

for (const [reportName, moduleName] of [
    ["Equipment History", "equipment_history"],
    ["Equipment Register", "equipment_register"],
    ["Fleet Cost Analysis", "fleet_cost_analysis"],
    ["Preventive Maintenance Summary", "preventive_maintenance_summary"],
    ["Upcoming Document Expiries", "upcoming_document_expiries"],
    ["Risk and Opportunity Register", "risk_and_opportunity_register"],
]) {
    const source = readFileSync(
        `sotrama/tp/report/${moduleName}/${moduleName}.js`,
        "utf8",
    );
    runInNewContext(source, context, { filename: `${moduleName}.js` });

    const filters = reports[reportName].filters;
    const companyFilter = filters.find((filter) => filter.fieldname === "company");
    assert.equal(companyFilter.default, "COMPANY-A");
    if (moduleName !== "risk_and_opportunity_register") {
        assert.equal(
            companyFilter.get_query().query,
            "sotrama.tp.settings.search_fleet_report_companies",
        );
    }
    const vehicleFilter = filters.find((filter) => filter.fieldname === "vehicle");

    if (!vehicleFilter) continue;

    assert.equal(typeof companyFilter.on_change, "function");
    const calls = [];
    companyFilter.on_change({
        set_filter_value: (...args) => calls.push(args),
    });
    assert.deepEqual(calls, [["vehicle", ""]]);

    selectedCompany = "COMPANY-B";
    const expectedVehicleFilters = [
        ["docstatus", "=", 1],
        ...(["fleet_cost_analysis", "upcoming_document_expiries"].includes(moduleName)
            ? [["vehicle_status", "not in", ["Retired", "Scrapped"]]]
            : []),
    ];
    assert.deepEqual(
        JSON.parse(JSON.stringify(vehicleFilter.get_query())).filters.sort((a, b) =>
            a[0].localeCompare(b[0]),
        ),
        [...expectedVehicleFilters, ["company", "=", "COMPANY-B"]].sort((a, b) =>
            a[0].localeCompare(b[0]),
        ),
    );
    selectedCompany = "";
    assert.deepEqual(
        JSON.parse(JSON.stringify(vehicleFilter.get_query())).filters.sort((a, b) =>
            a[0].localeCompare(b[0]),
        ),
        expectedVehicleFilters.sort((a, b) => a[0].localeCompare(b[0])),
    );
}

console.log("Fleet report Company defaults, scoped lookups and dependent Vehicle filters are covered.");
