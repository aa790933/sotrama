const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { runInNewContext } = require("node:vm");

const reports = {};
let selectedCompany = "COMPANY-A";
let defaultCompany = "COMPANY-A";
const context = {
    __: (value) => value,
    frappe: {
        query_reports: reports,
        query_report: {
            get_filter_value: () => selectedCompany,
        },
        defaults: {
            get_user_default: (key) => (key === "Company" ? defaultCompany : null),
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
    assert.equal(
        companyFilter.get_query().query,
        moduleName === "risk_and_opportunity_register"
            ? "sotrama.tp.report.risk_and_opportunity_register.risk_and_opportunity_register.search_risk_opportunity_companies"
            : "sotrama.tp.settings.search_fleet_report_companies",
    );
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

defaultCompany = null;
runInNewContext(
    readFileSync("sotrama/tp/report/equipment_register/equipment_register.js", "utf8"),
    context,
    { filename: "equipment_register.js (no user default)" },
);
assert.equal(
    reports["Equipment Register"].filters[0].default,
    null,
    "Fleet reports must leave Company unset when the user has no default instead of inventing one",
);

const fleetCostChart = reports["Fleet Cost Analysis"].get_chart_data([], [
    { vehicle: "VEH-1", license_plate: "PLATE-1", currency: "DZD", total_cost: 120 },
    { vehicle: "VEH-2", license_plate: "PLATE-2", currency: "DZD", total_cost: 80 },
]);
assert.deepEqual(fleetCostChart.data.labels, ["PLATE-1", "PLATE-2"]);
assert.deepEqual(fleetCostChart.data.datasets[0].values, [120, 80]);
assert.equal(fleetCostChart.type, "bar");
assert.equal(
    reports["Fleet Cost Analysis"].get_chart_data([], [
        { vehicle: "VEH-1", currency: "DZD", total_cost: 120 },
        { vehicle: "VEH-2", currency: "EUR", total_cost: 80 },
    ]),
    undefined,
    "Mixed-currency results must not render a misleading single-series chart",
);
assert.equal(
    reports["Fleet Cost Analysis"].get_chart_data([], []),
    undefined,
    "Empty results must not render a chart",
);

console.log("Fleet report Company defaults, scoped lookups and dependent Vehicle filters are covered.");
