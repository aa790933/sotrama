const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function loadHandlers(
	path,
	{ canCreate = () => true, frappeOverrides = {}, locals = {}, Dialog } = {},
) {
	const handlers = {};
	const frappe = {
		ui: {
			Dialog,
			form: {
				on(doctype, events) {
					handlers[doctype] = events;
				},
			},
		},
		utils: { flt: (value) => Number(value) || 0 },
		model: { can_create: canCreate },
			perm: { has_perm: () => true },
	};
	Object.assign(frappe, frappeOverrides);

	vm.runInNewContext(fs.readFileSync(path, "utf8"), {
		frappe,
		locals,
		__: (value) => value,
	});

	return handlers;
}

function makeForm({ isNew = false, docstatus = 0, permissions = [], company = "SOTRAMA", doc = {} } = {}) {
	return {
		perm: permissions,
	    doc: { docstatus, company, ...doc },
		fields_dict: {},
		buttons: [],
        queries: {},
		is_new: () => isNew,
		set_value(values, value) {
			Object.assign(this.doc, typeof values === "string" ? { [values]: value } : values);
			return Promise.resolve();
		},
		add_custom_button(...args) {
			this.buttons.push(args);
		},
		add_child(fieldname, values = {}) {
			this.doc[fieldname] ||= [];
			const row = { ...values };
			this.doc[fieldname].push(row);
			return row;
		},
		set_query(fieldname, parentfieldOrCallback, callback) {
			const key = callback ? `${parentfieldOrCallback}.${fieldname}` : fieldname;
			this.queries[key] = callback || parentfieldOrCallback;
        },
		refresh_field() {},
		dashboard: { show_alert() {} },
	};
}

let form;
const settingsHandlers = loadHandlers("sotrama/public/js/sotrama_settings.js", {
	frappeOverrides: {
		user: { has_role: (role) => role === "HR Manager" },
		perm: { has_perm: (doctype, level, permission) => {
			if (doctype === "Company") return permission === "read";
			if (doctype === "Designation") return permission === "read" || permission === "create";
			return false;
		} },
		set_route() {},
	},
})["Sotrama Settings"];
form = makeForm();
settingsHandlers.refresh(form);
assert.deepEqual(
	form.buttons.map(([label]) => label),
	["Open Companies", "Open Designations", "Import Missing BTPH Job Titles"],
	"Company, HR navigation and the explicit BTPH import action must appear only for permitted users",
);

let importConfirmation = "";
let importCall;
const settingsImportAction = loadHandlers("sotrama/public/js/sotrama_settings.js", {
	frappeOverrides: {
		user: { has_role: (role) => role === "HR Manager" },
		perm: { has_perm: () => true },
		set_route() {},
		confirm(message, onYes) { importConfirmation = message; onYes(); },
		call(args) { importCall = args; },
	},
})["Sotrama Settings"];
form = makeForm();
settingsImportAction.refresh(form);
form.buttons.find(([label]) => label === "Import Missing BTPH Job Titles")[1]();
assert.match(importConfirmation, /202-title French BTPH catalogue/);
assert.equal(
	importCall.method,
	"sotrama.sotrama.doctype.sotrama_settings.sotrama_settings.create_missing_public_works_designations",
	"The import action must call the explicit server-side catalogue operation after confirmation",
);
assert.equal(importCall.callback, undefined, "The BTPH import must not reload Sotrama Settings and discard unsaved edits");
assert.equal(importCall.error, undefined, "Frappe's standard request handler must surface server errors without reloading the form");

const settingsWithoutDesignationCreate = loadHandlers("sotrama/public/js/sotrama_settings.js", {
	frappeOverrides: {
		user: { has_role: (role) => role === "HR Manager" },
		perm: { has_perm: (doctype, level, permission) => {
			if (doctype === "Company") return permission === "read";
			return doctype === "Designation" && permission === "read";
		} },
		set_route() {},
	},
})["Sotrama Settings"];
form = makeForm();
settingsWithoutDesignationCreate.refresh(form);
assert.deepEqual(
	form.buttons.map(([label]) => label),
	["Open Companies", "Open Designations"],
	"HR users without Designation create permission must not see the seed action",
);

const settingsWithoutCompanyRead = loadHandlers("sotrama/public/js/sotrama_settings.js", {
	frappeOverrides: {
		user: { has_role: () => false },
		perm: { has_perm: () => false },
		set_route() {},
	},
})["Sotrama Settings"];
form = makeForm();
settingsWithoutCompanyRead.refresh(form);
assert.equal(form.buttons.length, 0, "Users without Company or HR permissions must not see setup navigation actions");

const jobCard = loadHandlers("sotrama/public/js/job_card.js")["Maintenance Job Card"];
form = makeForm({ isNew: false, permissions: [{ create: true, write: false }] });
jobCard.refresh(form);
assert.equal(form.buttons.length, 0, "Create-only users must not edit saved job-card drafts");

form = makeForm({ isNew: true, permissions: [{ create: true, write: false }] });
jobCard.refresh(form);
assert.equal(form.buttons.length, 3, "Create permission must expose all add-entry actions on new job cards");

form = makeForm({ isNew: false, permissions: [{ create: false, write: true }] });
jobCard.refresh(form);
assert.equal(form.buttons.length, 3, "Write permission must expose all add-entry actions on saved drafts");
form = makeForm({ isNew: false, permissions: [{ write: false }, { write: false }, { write: true }] });
jobCard.refresh(form);
assert.equal(form.buttons.length, 0, "Field-level write permission must not expose draft add-entry actions");

form = makeForm({ isNew: false, docstatus: 1, permissions: [{ create: true, write: true }] });
jobCard.refresh(form);
assert.equal(form.buttons.length, 0, "Submitted job cards must not expose draft add-entry actions");

const meterReading = loadHandlers("sotrama/public/js/vehicle_meter_reading.js")["Vehicle Meter Reading"];
form = makeForm({ doc: { entry_mode: "Manual Correction" } });
meterReading.setup(form);
assert.deepEqual(
	JSON.parse(JSON.stringify(form.queries.correction_of().filters)),
	{ docstatus: 1, superseded_by: ["is", "not set"], name: ["=", ""] },
	"Manual corrections must select Vehicle and Meter Type before searching for an original reading",
);
form.doc.vehicle = "VEHICLE-A";
form.doc.meter_type = "Odometer";
assert.deepEqual(
	JSON.parse(JSON.stringify(form.queries.correction_of().filters)),
	{ docstatus: 1, superseded_by: ["is", "not set"], vehicle: "VEHICLE-A", meter_type: "Odometer" },
	"Manual corrections must offer only active readings for the selected Vehicle and Meter Type",
);
form.doc.correction_of = "VMR-001";
form.doc.reading_datetime = "2026-12-01 10:00:00";
form.doc.vehicle = "VEHICLE-B";
meterReading.vehicle(form);
assert.equal(form.doc.correction_of, "", "Changing Vehicle must clear a stale correction target");
assert.equal(form.doc.reading_datetime, "", "Changing Vehicle must clear the copied original timestamp");

const inspection = loadHandlers("sotrama/public/js/inspection.js")["Vehicle Inspection"];
form = makeForm({ doc: { inspection_type: "Pre-Use", company: "SOTRAMA" } });
inspection.setup(form);
assert.deepEqual(
	JSON.parse(JSON.stringify(form.queries.driver().filters)),
	{ docstatus: 1, status: "Active", company: "SOTRAMA" },
	"Routine inspections must select only active drivers in the vehicle company",
);
assert.equal(
    form.queries.supervisor().query,
    "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.search_workshop_employees",
    "Inspection supervisor lookup must use the scoped Employee endpoint",
);
assert.equal(form.queries.supervisor().filters.company, "SOTRAMA");
form = makeForm({ doc: { inspection_type: "Post-Incident", company: "SOTRAMA" } });
inspection.setup(form);
assert.deepEqual(
	JSON.parse(JSON.stringify(form.queries.driver().filters)),
	{ docstatus: 1, company: "SOTRAMA" },
	"Post-incident inspections must allow the inactive driver involved in the event",
);
form = makeForm({ isNew: false, permissions: [{ create: true, write: false }] });
inspection.refresh(form);
assert.equal(form.buttons.length, 0, "Create-only users must not edit saved inspection drafts");

form = makeForm({ isNew: true, permissions: [{ create: true, write: false }] });
inspection.refresh(form);
assert.equal(form.buttons.length, 1, "Create permission must expose the checklist action on new inspections");

form = makeForm({ isNew: false, permissions: [{ create: false, write: true }] });
inspection.refresh(form);
assert.equal(form.buttons.length, 1, "Write permission must expose the checklist action on saved drafts");
form = makeForm({ isNew: false, permissions: [{ write: false }, { write: false }, { write: true }] });
inspection.refresh(form);
assert.equal(form.buttons.length, 0, "Field-level write permission must not expose draft checklist actions");

form = makeForm({ isNew: false, docstatus: 1, permissions: [{ create: true, write: true }] });
inspection.refresh(form);
assert.equal(form.buttons.length, 0, "Submitted inspections must not expose draft checklist actions");

const jobCardChildren = loadHandlers("sotrama/public/js/job_card.js");
assert.equal(
	jobCardChildren["Job Card Part"].item,
	undefined,
	"Job Card Part Item name/UOM must come from native fetch_from, not a manual JS lookup",
);
for (const [childDoctype, fieldname] of [
	["Job Card Part", "parts_used"],
	["Job Card Labour", "labour_lines"],
	["Job Card Other Cost", "other_costs"],
]) {
	const handlers = jobCardChildren[childDoctype];
	assert.equal(typeof handlers[`${fieldname}_remove`], "function", `${fieldname} must recalculate after removing one row`);
	assert.equal(typeof handlers[`${fieldname}_delete`], "function", `${fieldname} must recalculate after bulk deletion`);
}

form = makeForm({ doc: {
	parts_used: [],
	labour_lines: [{ amount: 12 }],
	other_costs: [{ amount: 3 }],
	total_parts_cost: 0,
} });
jobCardChildren["Job Card Part"].parts_used_remove(form);
assert.equal(form.doc.total_parts_cost, 0);
assert.equal(form.doc.estimated_parts_cost, 0);
assert.equal(form.doc.total_labour_cost, 12);
assert.equal(form.doc.total_other_cost, 3);
assert.equal(form.doc.estimated_total_cost, 15);
assert.equal(form.doc.total_cost, 15, "Single-row part removal must refresh the job-card total");

form = makeForm({ doc: {
	parts_used: [],
	labour_lines: [{ amount: 12 }],
	other_costs: [{ amount: 3 }],
	total_parts_cost: 0,
} });
jobCardChildren["Job Card Part"].parts_used_delete(form);
assert.equal(form.doc.total_cost, 15, "Bulk part deletion must refresh the job-card total");

form = makeForm({ doc: {
	parts_used: [{ amount: 20 }],
	labour_lines: [],
	other_costs: [{ amount: 3 }],
	total_parts_cost: 50,
} });
jobCardChildren["Job Card Labour"].labour_lines_remove(form);
assert.equal(form.doc.total_cost, 53, "Actual stock valuation must remain in the recorded total");
assert.equal(form.doc.estimated_total_cost, 23, "Estimated parts must remain separate from actual valuation");

form = makeForm({ doc: {
	parts_used: [{ amount: 20 }],
	labour_lines: [{ amount: 12 }],
	other_costs: [],
	total_parts_cost: 50,
} });
jobCardChildren["Job Card Other Cost"].other_costs_remove(form);
assert.equal(form.doc.total_cost, 62, "Actual stock valuation must remain in the recorded total");
assert.equal(form.doc.estimated_total_cost, 32);

const inspectionChildren = loadHandlers("sotrama/public/js/inspection.js");
const inspectionItems = inspectionChildren["Inspection Item"];
assert.equal(typeof inspectionItems.inspection_items_remove, "function", "Inspection summary must refresh after one check is removed");
assert.equal(typeof inspectionItems.inspection_items_delete, "function", "Inspection summary must refresh after bulk deletion");
form = makeForm({ doc: {
	inspection_items: [{ status: "Okay", remarks: "" }],
} });
inspectionItems.inspection_items_remove(form);
assert.equal(form.doc.total_defects, 0);
assert.equal(form.doc.overall_status, "Pass", "Removing a defective check must refresh the inspection result");
form = makeForm({ doc: { inspection_items: [{ status: "Okay", remarks: "" }] } });
inspectionItems.inspection_items_delete(form);
assert.equal(form.doc.overall_status, "Pass", "Bulk check deletion must refresh the inspection result");

const inspectionDialogs = [];
class TestDialog {
	constructor(options) { this.options = options; inspectionDialogs.push(this); }
	show() { this.shown = true; }
	hide() { this.hidden = true; }
}
const inspectionWithDialog = loadHandlers("sotrama/public/js/inspection.js", {
	Dialog: TestDialog,
})["Vehicle Inspection"];
form = makeForm({ isNew: true, permissions: [{ create: true }], doc: {
	inspection_items: [{ category: "Existing", item_details: "Existing point", status: "Okay" }],
} });
inspectionWithDialog.refresh(form);
assert.equal(form.buttons[0][0], "Add Custom Check");
form.buttons[0][1]();
assert.equal(inspectionDialogs.length, 1);
assert.deepEqual(
	Array.from(inspectionDialogs[0].options.fields, (field) => field.fieldname),
	["category", "item_details"],
	"A custom inspection check must ask for a category and a clear inspection point without placeholder values",
);
inspectionDialogs[0].options.primary_action({ category: "  ", item_details: "  " });
assert.equal(form.doc.inspection_items.length, 1, "Blank custom checks must not be added");
assert.equal(inspectionDialogs[0].hidden, undefined, "The dialog must remain open until valid details are supplied");
inspectionDialogs[0].options.primary_action({ category: "Hydraulic system", item_details: "Check hose leaks" });
assert.equal(form.doc.inspection_items[1].category, "Hydraulic system");
assert.equal(form.doc.inspection_items[1].status, "Not Checked");
assert.notEqual(form.doc.inspection_items[1].is_safety_critical, 1, "Custom checks must not be marked safety-critical without an explicit assessment");
assert.equal(inspectionDialogs[0].hidden, true);

const vehicleHandlers = loadHandlers("sotrama/public/js/vehicle.js", {
	canCreate: (doctype) => doctype === "Maintenance Job Card",
})["Fleet Vehicle"];
form = makeForm({ docstatus: 1, doc: { name: "VEH-001", company: "SOTRAMA" } });
vehicleHandlers.refresh(form);
assert.deepEqual(form.buttons.map(([label]) => label), ["Create Job Card"], "Vehicle actions must only show doctypes the user can create");

const breakdownRefresh = loadHandlers("sotrama/public/js/breakdown.js")["Breakdown Incident"].refresh;
form = makeForm({ docstatus: 1, doc: { name: "BRK-001", status: "Reported" } });
breakdownRefresh(form);
assert.equal(form.buttons.length, 0, "Read-only users must not see Breakdown status actions");
form = makeForm({ docstatus: 1, doc: { name: "BRK-001", status: "Reported", linked_job_card: "MC-001" } });
breakdownRefresh(form);
assert.deepEqual(form.buttons.map(([label]) => label), ["Open Job Card"], "Read-only users with linked-record access must retain navigation");
const breakdownWithoutJobCardRead = loadHandlers("sotrama/public/js/breakdown.js", {
	frappeOverrides: { perm: { has_perm: () => false } },
})["Breakdown Incident"].refresh;
form = makeForm({ docstatus: 1, doc: { name: "BRK-001", status: "Reported", linked_job_card: "MC-001" } });
breakdownWithoutJobCardRead(form);
assert.equal(form.buttons.length, 0, "Users without Job Card read permission must not see the navigation action");
form = makeForm({ docstatus: 1, permissions: [{ write: true }], doc: { name: "BRK-001", status: "Reported" } });
breakdownRefresh(form);
assert.equal(form.buttons.length, 2, "Users with write permission must see valid Breakdown status actions");
form = makeForm({ docstatus: 1, permissions: [{ write: false }, { write: false }, { write: true }], doc: { name: "BRK-001", status: "Reported" } });
breakdownRefresh(form);
assert.equal(form.buttons.length, 0, "Field-level write permission must not expose document status actions");

const driverRefresh = loadHandlers("sotrama/public/js/driver.js")["Fleet Driver"].refresh;
form = makeForm({ docstatus: 1, doc: { name: "DRV-001", status: "Active" } });
driverRefresh(form);
assert.equal(form.buttons.length, 0, "Read-only users must not see Driver status actions");
form = makeForm({ docstatus: 1, permissions: [{ write: true }], doc: { name: "DRV-001", status: "Active" } });
driverRefresh(form);
assert.equal(form.buttons.length, 3, "Users with write permission must see valid Driver status actions");
form = makeForm({ docstatus: 1, permissions: [{ write: false }, { write: false }, { write: true }], doc: { name: "DRV-001", status: "Active" } });
driverRefresh(form);
assert.equal(form.buttons.length, 0, "Field-level write permission must not expose Driver status actions");

const scheduleRefresh = loadHandlers("sotrama/public/js/fleet_maintenance_plan.js")["Fleet Maintenance Plan"].refresh;
form = makeForm({ docstatus: 1, doc: { name: "FMP-2026-0001", status: "Active" } });
scheduleRefresh(form);
assert.equal(form.buttons.length, 0, "Read-only users must not see Fleet Maintenance Plan status actions");
form = makeForm({ docstatus: 1, permissions: [{ write: true }], doc: { name: "FMP-2026-0001", status: "Active" } });
scheduleRefresh(form);
assert.equal(form.buttons.length, 2, "Users with write permission must see valid Fleet Maintenance Plan status actions");
form = makeForm({ docstatus: 1, permissions: [{ write: false }, { write: false }, { write: true }], doc: { name: "FMP-2026-0001", status: "Active" } });
scheduleRefresh(form);
assert.equal(form.buttons.length, 0, "Field-level write permission must not expose schedule status actions");
form = makeForm({ docstatus: 1, doc: { name: "FMP-2026-0001", status: "Completed", next_schedule: "FMP-2026-0002" } });
scheduleRefresh(form);
assert.deepEqual(form.buttons.map(([label]) => label), ["Open Next Schedule"], "Read-only users must retain navigation to the generated successor schedule");

form = makeForm({ docstatus: 1, doc: { name: "INSP-001", has_critical_defect: 1, critical_defect_cleared_by: "INSP-002" } });
inspection.refresh(form);
assert.deepEqual(form.buttons.map(([label]) => label), ["Open Follow-up Inspection"], "Users with read access must retain follow-up navigation");
const inspectionWithoutRead = loadHandlers("sotrama/public/js/inspection.js", {
	frappeOverrides: { perm: { has_perm: () => false } },
})["Vehicle Inspection"].refresh;
form = makeForm({ docstatus: 1, doc: { name: "INSP-001", has_critical_defect: 1, critical_defect_cleared_by: "INSP-002" } });
inspectionWithoutRead(form);
assert.equal(form.buttons.length, 0, "Users without follow-up read access must not see the navigation action");
const inspectionWithoutCreate = loadHandlers("sotrama/public/js/inspection.js", {
	canCreate: () => false,
})["Vehicle Inspection"].refresh;
form = makeForm({ docstatus: 1, doc: { name: "INSP-001", has_critical_defect: 1 } });
inspectionWithoutCreate(form);
assert.equal(form.buttons.length, 0, "Users without Inspection create permission must not see the follow-up action");

const operationalTask = loadHandlers("sotrama/public/js/operational_task.js")["Operational Task"];
form = makeForm();
operationalTask.setup(form);
assert.equal(
    form.queries.supervisor().query,
    "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.search_workshop_employees",
    "Operational Task supervisor lookup must use the scoped Employee endpoint",
);
assert.equal(form.queries.supervisor().filters.company, "SOTRAMA");
assert.equal(typeof operationalTask.refresh, "function", "Existing vehicle-status warning must remain available");
assert.equal(typeof operationalTask.vehicle, "function", "Vehicle selection must continue to derive company and primary driver");
assert.equal(typeof operationalTask.start_odometer, "function");
assert.equal(typeof operationalTask.end_odometer, "function");

const logisticsPlan = loadHandlers("sotrama/public/js/fleet_logistics_plan.js")["Fleet Logistics Plan"];
form = makeForm({ doc: { company: "SOTRAMA", project: "PRJ-PLAN" } });
logisticsPlan.setup(form);
assert.deepEqual(
	JSON.parse(JSON.stringify(form.queries["allocations.fleet_vehicle"]().filters)),
	{
		company: "SOTRAMA",
		docstatus: 1,
		vehicle_status: ["not in", ["Out of Service", "Under Repair", "Retired", "Scrapped"]],
	},
	"Logistics allocations must not offer vehicles the server rejects as unavailable",
);
assert.deepEqual(
	JSON.parse(JSON.stringify(form.queries.project().filters)),
	{ company: "SOTRAMA" },
	"Fleet Logistics Plan project lookup must stay within the selected Company",
);
assert.deepEqual(
	JSON.parse(JSON.stringify(form.queries["allocations.project"]().filters)),
	{ company: "SOTRAMA", project: "PRJ-PLAN" },
	"Allocation projects must match the plan project when the plan is project-scoped",
);

const internalRequest = loadHandlers("sotrama/public/js/internal_material_request.js")["Internal Material Request"];
form = makeForm();
internalRequest.setup(form);
assert.deepEqual(
	JSON.parse(JSON.stringify(form.queries.material_request().filters)),
	{ docstatus: 0 },
	"Internal Material Request must offer only draft ERPNext Material Requests the server accepts",
);

for (const [script, doctype] of [
	["sotrama/public/js/equipment_history_printout.js", "Equipment History Printout"],
	["sotrama/public/js/preventive_maintenance_summary_printout.js", "Preventive Maintenance Summary Printout"],
]) {
	const printout = loadHandlers(script)[doctype];
	form = makeForm();
	printout.setup(form);
	assert.deepEqual(
		JSON.parse(JSON.stringify(form.queries.vehicle().filters)),
		{ docstatus: 1 },
		`${doctype} must offer only submitted Fleet Vehicles`,
	);
}

let jobCardMessages = 0;
const jobCardOdometer = loadHandlers("sotrama/public/js/job_card.js", {
	frappeOverrides: {
		msgprint() { jobCardMessages += 1; },
	},
})["Maintenance Job Card"];
form = makeForm({ doc: { odometer_before: 10, odometer_after: 0 } });
jobCardOdometer.odometer_after(form);
assert.equal(jobCardMessages, 1, "A zero Odometer After below Odometer Before must be rejected");
assert.equal(form.doc.odometer_after, "", "An invalid zero Odometer After must be cleared");
form = makeForm({ doc: { odometer_before: 0, odometer_after: 5 } });
jobCardOdometer.odometer_before(form);
assert.equal(jobCardMessages, 1, "A zero Odometer Before must not be treated as blank");
assert.equal(form.doc.odometer_after, 5);

const driverSource = fs.readFileSync("sotrama/public/js/driver.js", "utf8");
assert.doesNotMatch(driverSource, /cell_number|personal_email/);
assert.match(driverSource, /'employee_name', 'company', 'company_email'/);
assert.doesNotMatch(driverSource, /phone:\s*message\./);
assert.doesNotMatch(driverSource, /email:\s*message\.company_email\s*\|\|/);

async function runAsyncRaceTests() {
	const driver = loadHandlers("sotrama/public/js/driver.js", {
		frappeOverrides: {
			db: {
				get_value: () => Promise.resolve({
					message: {
						employee_name: "Old Employee",
						company: "OLD-COMPANY",
						company_email: "old@example.invalid",
						date_of_joining: "2020-01-01",
					},
				}),
			},
		},
	})["Fleet Driver"];
	form = makeForm({ doc: { employee: "EMP-OLD", driver_name: "Current Name", company: "CURRENT-COMPANY" } });
	const pending = driver.employee(form);
	form.doc.employee = "EMP-NEW";
	await pending;
	assert.equal(form.doc.driver_name, "Current Name", "A stale Employee lookup must not overwrite the newly selected Employee");
	assert.equal(form.doc.company, "CURRENT-COMPANY", "A stale Employee lookup must not change the Driver Company");

	const vehicleLookups = {};
	const vehicle = loadHandlers("sotrama/public/js/vehicle.js", {
		frappeOverrides: {
			db: {
				get_value: (doctype, name) => new Promise((resolve) => {
					vehicleLookups[name] = resolve;
				}),
			},
		},
	})["Fleet Vehicle"];
	form = makeForm({ doc: {
		company: "COMPANY-A",
		parts_warehouse: "WH-OLD",
		cost_center: "CC-OLD",
		department: "DEP-OLD",
	} });
	const pendingCompanyLookups = vehicle.company(form);
	form.doc.parts_warehouse = "WH-NEW";
	form.doc.cost_center = "CC-NEW";
	form.doc.department = "DEP-NEW";
	vehicleLookups["WH-OLD"]({ message: { company: "COMPANY-B" } });
	vehicleLookups["CC-OLD"]({ message: { company: "COMPANY-B" } });
	vehicleLookups["DEP-OLD"]({ message: { company: "COMPANY-B" } });
	await pendingCompanyLookups;
	assert.equal(form.doc.parts_warehouse, "WH-NEW", "A stale Warehouse lookup must not clear a newly selected same-company value");
	assert.equal(form.doc.cost_center, "CC-NEW", "A stale Cost Center lookup must not clear a newly selected same-company value");
	assert.equal(form.doc.department, "DEP-NEW", "A stale Department lookup must not clear a newly selected same-company value");

	let resolveCompanyDefaults;
	const vehicleDefaults = loadHandlers("sotrama/public/js/vehicle.js", {
		frappeOverrides: {
			call: () => new Promise((resolve) => {
				resolveCompanyDefaults = resolve;
			}),
		},
	})["Fleet Vehicle"];
	form = makeForm({ isNew: true, doc: { company: "COMPANY-A" } });
	const pendingDefaults = vehicleDefaults.company(form);
	await new Promise((resolve) => setImmediate(resolve));
	form.doc.company = "COMPANY-B";
	resolveCompanyDefaults({
		message: {
			default_department: "DEP-A",
			default_cost_center: "CC-A",
			default_parts_warehouse: "WH-A",
		},
	});
	await pendingDefaults;
	assert.equal(form.doc.department, undefined, "A stale Company-default response must not apply another Company's Department");
	assert.equal(form.doc.cost_center, undefined, "A stale Company-default response must not apply another Company's Cost Center");
	assert.equal(form.doc.parts_warehouse, undefined, "A stale Company-default response must not apply another Company's Warehouse");

	const defaultFailureAlerts = [];
	const vehicleDefaultFailure = loadHandlers("sotrama/public/js/vehicle.js", {
		frappeOverrides: {
			call: () => Promise.reject(new Error("settings unavailable")),
			show_alert: (alert) => defaultFailureAlerts.push(alert),
		},
	})["Fleet Vehicle"];
	form = makeForm({ isNew: true, doc: { company: "COMPANY-A" } });
	await vehicleDefaultFailure.company(form);
	assert.equal(defaultFailureAlerts.length, 1, "Company-default lookup failures must be visible to the user");

	const policyFailureAlerts = [];
	const driverPolicyFailure = loadHandlers("sotrama/public/js/driver.js", {
		frappeOverrides: {
			user: { has_role: (role) => role === "HR Manager" },
			db: { get_single_value: () => Promise.reject(new Error("settings unavailable")) },
			show_alert: (alert) => policyFailureAlerts.push(alert),
		},
	})["Fleet Driver"];
	form = makeForm({ doc: { name: "DRV-SETTINGS-001" } });
	form.fields_dict.employee = {};
	form.toggle_display = () => {};
	form.set_df_property = (fieldname, property, value) => {
		form.df_properties ||= {};
		form.df_properties[`${fieldname}.${property}`] = value;
	};
	driverPolicyFailure.refresh(form);
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.df_properties["employee.reqd"], true, "Unknown Employee-link policy must fail closed in the form");
	assert.equal(policyFailureAlerts.length, 1, "Employee-link policy lookup failures must be explained");

	const pendingCorrections = [];
	const correctionMessages = [];
	const correctionAlerts = [];
	const asyncMeterReading = loadHandlers("sotrama/public/js/vehicle_meter_reading.js", {
		frappeOverrides: {
			db: {
				get_value: (...args) => new Promise((resolve, reject) => pendingCorrections.push({ args, resolve, reject })),
			},
			msgprint: (message) => correctionMessages.push(message),
			show_alert: (alert) => correctionAlerts.push(alert),
		},
	})["Vehicle Meter Reading"];
	form = makeForm({
		doc: {
			entry_mode: "Manual Correction",
			vehicle: "VEHICLE-B",
			meter_type: "Odometer",
			correction_of: "VMR-A",
		},
	});
	asyncMeterReading.correction_of(form);
	form.doc.correction_of = "VMR-B";
	asyncMeterReading.correction_of(form);
	form.doc.correction_of = "VMR-A";
	asyncMeterReading.correction_of(form);
	pendingCorrections[0].resolve({
		message: {
			vehicle: "VEHICLE-A", company: "COMPANY-A", meter_type: "Odometer",
			reading_datetime: "2026-12-01 08:00:00", docstatus: 1, superseded_by: null,
		},
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.vehicle, "VEHICLE-B", "A stale correction lookup must not overwrite the selected Vehicle");
	assert.equal(form.doc.reading_datetime, undefined, "A stale correction lookup must not populate its timestamp");
	pendingCorrections[2].resolve({
		message: {
			vehicle: "VEHICLE-B", company: "COMPANY-B", meter_type: "Odometer",
			reading_datetime: "2026-12-02 08:00:00", docstatus: 1, superseded_by: null,
		},
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.company, "COMPANY-B");
	assert.equal(form.doc.reading_datetime, "2026-12-02 08:00:00");
	form.doc.correction_of = "VMR-C";
	asyncMeterReading.correction_of(form);
	pendingCorrections[3].resolve({
		message: {
			vehicle: "VEHICLE-B", company: "COMPANY-B", meter_type: "Odometer",
			reading_datetime: "2026-12-03 08:00:00", docstatus: 1, superseded_by: "VMR-D",
		},
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.correction_of, "", "A superseded original reading must be rejected in the form");
	assert.equal(correctionMessages.length, 1, "Rejected correction references must explain the reason");
	form.doc.correction_of = "VMR-NETWORK-ERROR";
	asyncMeterReading.correction_of(form);
	assert.equal(pendingCorrections.length, 5, `Expected network lookup; correction=${form.doc.correction_of}, setting=${form._setting_correction_reference}`);
	pendingCorrections[4].reject(new Error("network unavailable"));
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(correctionAlerts.length, 1, "Correction lookup failures must be visible without hiding the selected reference");

	for (const [path, doctype, applicableFor] of [
		["sotrama/public/js/fleet_logistics_plan.js", "Fleet Logistics Plan", "Fleet Logistics Plan"],
		["sotrama/public/js/tool_custody_voucher.js", "Tool Custody Voucher", "Tool Custody Voucher"],
		["sotrama/public/js/equipment_register_printout.js", "Equipment Register Printout", "Equipment Register Printout"],
		["sotrama/public/js/risk_opportunity_register_printout.js", "Risk Opportunity Register Printout", "Risk Opportunity Register Printout"],
	]) {
		const handlers = loadHandlers(path)[doctype];
		const companyForm = makeForm();
		handlers.setup(companyForm);
		const companyQuery = companyForm.queries.company();
		assert.equal(companyQuery.query, "sotrama.tp.settings.search_companies_for_doctype");
		assert.equal(companyQuery.filters.applicable_for, applicableFor);
	}

	const pendingTaskVehicleLookups = [];
	const operationalTaskVehicle = loadHandlers("sotrama/public/js/operational_task.js", {
		frappeOverrides: {
			db: {
				get_value: (doctype, name, fields) => new Promise((resolve) => {
					pendingTaskVehicleLookups.push({ doctype, name, fields, resolve });
				}),
			},
		},
	})["Operational Task"];
	form = makeForm({ doc: { vehicle: "VEHICLE-A", driver: "", company: "" } });
	operationalTaskVehicle.vehicle(form);
	form.doc.vehicle = "VEHICLE-B";
	operationalTaskVehicle.vehicle(form);
	form.doc.vehicle = "VEHICLE-A";
	operationalTaskVehicle.vehicle(form);
	pendingTaskVehicleLookups[0].resolve({
		message: { primary_driver: "DRIVER-STALE", company: "COMPANY-STALE", vehicle_status: "Active" },
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.driver, "", "An obsolete A-B-A vehicle lookup must not populate a stale driver");
	assert.equal(form.doc.company, "", "An obsolete A-B-A vehicle lookup must not populate a stale Company");
	pendingTaskVehicleLookups[2].resolve({
		message: { primary_driver: "DRIVER-CURRENT", company: "COMPANY-CURRENT", vehicle_status: "Active" },
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.driver, "DRIVER-CURRENT");
	assert.equal(form.doc.company, "COMPANY-CURRENT");
	form.doc.vehicle = "VEHICLE-B";
	operationalTaskVehicle.vehicle(form);
	assert.equal(form.doc.driver, "", "Changing Vehicle must clear a previous auto-selected Driver");
	assert.equal(form.doc.company, "", "Changing Vehicle must clear the previous derived Company");
	pendingTaskVehicleLookups[3].resolve({
		message: { primary_driver: "DRIVER-B", company: "COMPANY-B", vehicle_status: "Active" },
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.driver, "DRIVER-B");
	assert.equal(form.doc.company, "COMPANY-B");
	form.doc.driver = "MANUAL-DRIVER";
	form.doc.vehicle = "VEHICLE-C";
	operationalTaskVehicle.vehicle(form);
	assert.equal(form.doc.driver, "MANUAL-DRIVER", "Changing Vehicle must preserve a manually selected Driver");
	pendingTaskVehicleLookups[4].resolve({
		message: { primary_driver: "DRIVER-C", company: "COMPANY-C", vehicle_status: "Active" },
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.company, "COMPANY-C");
	assert.equal(form.doc.driver, "MANUAL-DRIVER");

	const pendingBreakdownVehicleLookups = [];
	const breakdownVehicle = loadHandlers("sotrama/public/js/breakdown.js", {
		frappeOverrides: {
			db: {
				get_value: (doctype, name, fields) => new Promise((resolve) => {
					pendingBreakdownVehicleLookups.push({ doctype, name, fields, resolve });
				}),
			},
		},
	})["Breakdown Incident"];
	form = makeForm({ doc: { vehicle: "VEHICLE-A", company: "", driver: "", location: "" } });
	breakdownVehicle.vehicle(form);
	pendingBreakdownVehicleLookups[0].resolve({
		message: { company: "COMPANY-A", primary_driver: "DRIVER-A", current_location: "SITE-A" },
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.driver, "DRIVER-A");
	assert.equal(form.doc.location, "SITE-A");
	form.doc.vehicle = "VEHICLE-B";
	breakdownVehicle.vehicle(form);
	assert.equal(form.doc.company, "");
	assert.equal(form.doc.driver, "", "Breakdown Vehicle change must clear the previous auto-selected Driver");
	assert.equal(form.doc.location, "", "Breakdown Vehicle change must clear the previous auto-selected Location");
	form.doc.vehicle = "VEHICLE-A";
	breakdownVehicle.vehicle(form);
	pendingBreakdownVehicleLookups[1].resolve({
		message: { company: "COMPANY-B", primary_driver: "DRIVER-B", current_location: "SITE-B" },
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.company, "", "An obsolete Breakdown Vehicle response must not restore stale Company");
	assert.equal(form.doc.driver, "", "An obsolete Breakdown Vehicle response must not restore stale Driver");
	pendingBreakdownVehicleLookups[2].resolve({
		message: { company: "COMPANY-A2", primary_driver: "DRIVER-A2", current_location: "SITE-A2" },
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.company, "COMPANY-A2");
	assert.equal(form.doc.driver, "DRIVER-A2");
	assert.equal(form.doc.location, "SITE-A2");
	form.doc.driver = "MANUAL-DRIVER";
	form.doc.location = "MANUAL-SITE";
	form.doc.vehicle = "VEHICLE-C";
	breakdownVehicle.vehicle(form);
	assert.equal(form.doc.driver, "MANUAL-DRIVER", "Breakdown Vehicle change must preserve a manual Driver");
	assert.equal(form.doc.location, "MANUAL-SITE", "Breakdown Vehicle change must preserve a manual Location");
	pendingBreakdownVehicleLookups[3].resolve({
		message: { company: "COMPANY-C", primary_driver: "DRIVER-C", current_location: "SITE-C" },
	});
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.company, "COMPANY-C");
	assert.equal(form.doc.driver, "MANUAL-DRIVER");
	assert.equal(form.doc.location, "MANUAL-SITE");

	const pendingMaintenancePlanVehicles = [];
	const maintenancePlanVehicle = loadHandlers("sotrama/public/js/fleet_maintenance_plan.js", {
		frappeOverrides: {
			db: {
				get_value: (doctype, name, fieldname) => new Promise((resolve) => {
					pendingMaintenancePlanVehicles.push({ doctype, name, fieldname, resolve });
				}),
			},
		},
	})["Fleet Maintenance Plan"];
	form = makeForm({ doc: { vehicle: "VEHICLE-A", company: "" } });
	maintenancePlanVehicle.vehicle(form);
	form.doc.vehicle = "VEHICLE-B";
	maintenancePlanVehicle.vehicle(form);
	form.doc.vehicle = "VEHICLE-A";
	maintenancePlanVehicle.vehicle(form);
	pendingMaintenancePlanVehicles[0].resolve({ message: { company: "COMPANY-STALE" } });
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.company, "", "A stale Maintenance Plan Vehicle lookup must not set Company");
	pendingMaintenancePlanVehicles[2].resolve({ message: { company: "COMPANY-CURRENT" } });
	await new Promise((resolve) => setImmediate(resolve));
	assert.equal(form.doc.company, "COMPANY-CURRENT");

	let resolveJobCardVehicle;
	const jobCard = loadHandlers("sotrama/public/js/job_card.js", {
		frappeOverrides: {
			db: {
				get_value: () => new Promise((resolve) => {
					resolveJobCardVehicle = resolve;
				}),
			},
		},
	})["Maintenance Job Card"];
	form = makeForm({ doc: {
		vehicle: "VEH-OLD",
		maintenance_schedule: "FMP-OLD",
		cost_center: "CC-OLD",
		odometer_before: 500,
	} });
	const pendingJobCardVehicle = jobCard.vehicle(form);
	form.doc.cost_center = "CC-MANUAL";
	form.doc.odometer_before = 650;
	resolveJobCardVehicle({
		message: { company: "COMPANY-OLD", cost_center: "CC-OLD", current_odometer: 700 },
	});
	await pendingJobCardVehicle;
	assert.equal(form.doc.cost_center, "CC-MANUAL", "A delayed Vehicle lookup must not overwrite a manually selected Cost Center");
	assert.equal(form.doc.odometer_before, 650, "A delayed Vehicle lookup must not overwrite a manually entered starting odometer");

	const pendingScheduleTypes = [];
	const jobCardSchedule = loadHandlers("sotrama/public/js/job_card.js", {
		frappeOverrides: {
			db: {
				get_value: (doctype, name, fields) => new Promise((resolve) => {
					pendingScheduleTypes.push({ doctype, name, fields, resolve });
				}),
			},
		},
	})["Maintenance Job Card"];
	const makeScheduleForm = (doc) => {
		const scheduleForm = makeForm({ doc });
		scheduleForm.dfProperties = {};
		scheduleForm.set_df_property = (fieldname, prop, value) => {
			scheduleForm.dfProperties[`${fieldname}.${prop}`] = value;
		};
		return scheduleForm;
	};

	form = makeScheduleForm({ job_nature: "Scheduled Service", maintenance_schedule: "FMP-OP" });
	let pendingSchedule = jobCardSchedule.maintenance_schedule(form);
	pendingScheduleTypes[0].resolve({ message: { schedule_type: "Operating Hours" } });
	await pendingSchedule;
	assert.equal(form.dfProperties["engine_hours_after.reqd"], 1, "Operating Hours schedules must require Engine Hours After at entry");

	form = makeScheduleForm({ job_nature: "Scheduled Service", maintenance_schedule: "FMP-MI" });
	pendingSchedule = jobCardSchedule.maintenance_schedule(form);
	pendingScheduleTypes[1].resolve({ message: { schedule_type: "Mileage" } });
	await pendingSchedule;
	assert.equal(form.dfProperties["engine_hours_after.reqd"], 0, "Mileage schedules must not require Engine Hours After");

	form = makeScheduleForm({ job_nature: "Repair", maintenance_schedule: "FMP-OP" });
	pendingSchedule = jobCardSchedule.maintenance_schedule(form);
	pendingScheduleTypes[2].resolve({ message: { schedule_type: "Operating Hours" } });
	await pendingSchedule;
	assert.equal(form.dfProperties["engine_hours_after.reqd"], 0, "Non-scheduled work must not require Engine Hours After");

	form = makeScheduleForm({ job_nature: "Scheduled Service", maintenance_schedule: "FMP-OP" });
	const staleSchedule = jobCardSchedule.maintenance_schedule(form);
	form.doc.maintenance_schedule = "FMP-MI";
	const currentSchedule = jobCardSchedule.maintenance_schedule(form);
	pendingScheduleTypes[4].resolve({ message: { schedule_type: "Mileage" } });
	await currentSchedule;
	pendingScheduleTypes[3].resolve({ message: { schedule_type: "Operating Hours" } });
	await staleSchedule;
	assert.equal(form.dfProperties["engine_hours_after.reqd"], 0, "A stale schedule-type response must not set Engine Hours After required");

	form = makeScheduleForm({ job_nature: "Scheduled Service", maintenance_schedule: "" });
	jobCardSchedule.maintenance_schedule(form);
	assert.equal(form.dfProperties["engine_hours_after.reqd"], 0, "Clearing the schedule must clear the Engine Hours After requirement");
}

runAsyncRaceTests()
	.then(() => process.stdout.write("Fleet form permission and async-race tests passed.\n"))
	.catch((error) => {
		console.error(error);
		process.exitCode = 1;
	});
