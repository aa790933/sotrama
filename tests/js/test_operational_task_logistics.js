const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const handlers = {};
let dialog;
const pendingPlanLookups = [];
const allocations = [
	{
		name: "ALLOC-001",
		allocation_title: "VEH-001 | 2026-12-03 08:00 - 2026-12-03 12:00",
		fleet_vehicle: "VEH-001",
		chauffeur: "DRV-001",
		equipment_operator: "DRV-002",
		project: "PROJECT-001",
		origin: "Site A",
		destination: "Site B",
		service_description: "Transport aggregates",
	},
	{
		name: "ALLOC-002",
		allocation_title: "VEH-002 | 2026-12-03 08:00 - 2026-12-03 12:00",
		fleet_vehicle: "VEH-002",
	},
];

class MockDialog {
	constructor(options) {
		this.options = options;
		this.visible = false;
		dialog = this;
	}
	show() { this.visible = true; }
	hide() { this.visible = false; }
}

const frappe = {
	ui: {
		Dialog: MockDialog,
		form: {
			on(doctype, events) { handlers[doctype] = events; },
		},
	},
	call({ method, args, callback }) {
		assert.equal(
			method,
			"sotrama.tp.doctype.operational_task.operational_task.get_logistics_plan_allocations",
		);
		pendingPlanLookups.push({ args, callback });
	},
	msgprint(message) { throw new Error(message); },
};

vm.runInNewContext(fs.readFileSync("sotrama/public/js/operational_task.js", "utf8"), {
	frappe,
	__: (value) => value,
});

function makeForm() {
    const previousValues = {
        vehicle: "OLD-VEHICLE",
        driver: "OLD-DRIVER",
        equipment_operator: "OLD-OPERATOR",
        origin: "Old origin",
        destination: "Old destination",
        project: "OLD-PROJECT",
        task_description: "Old assignment",
        mission_order_reference: "OLD-ORDER",
    };
	return {
        doc: {
            company: "COMPANY-A",
            logistics_plan: "FLP-001",
            logistics_plan_allocation: "OLD-ALLOCATION",
            logistics_allocation_title: "Old allocation",
            logistics_visa_by: "old-approver@example.invalid",
            logistics_visa_at: "2026-12-01 08:00:00",
            ...previousValues,
        },
        _logistics_allocation_values: previousValues,
		queries: {},
		set_query(fieldname, callback) { this.queries[fieldname] = callback; },
		set_value(fieldname, value) {
            if (typeof fieldname === "object") Object.assign(this.doc, fieldname);
            else this.doc[fieldname] = value;
			return Promise.resolve();
		},
	};
}

(async () => {
	const frm = makeForm();
	handlers["Operational Task"].setup(frm);
	assert.equal(
		JSON.stringify(frm.queries.logistics_plan()),
		JSON.stringify({ filters: { docstatus: 1, status: "Approved", company: "COMPANY-A" } }),
	);

		handlers["Operational Task"].logistics_plan(frm);
		assert.equal(pendingPlanLookups[0].args.plan_name, "FLP-001");
		for (const fieldname of [
			"vehicle", "driver", "equipment_operator", "origin", "destination",
			"project", "task_description", "mission_order_reference",
			"logistics_plan_allocation", "logistics_allocation_title",
			"logistics_visa_by", "logistics_visa_at",
		]) {
			assert.equal(frm.doc[fieldname], "", `${fieldname} must be cleared from the previous allocation`);
		}
		pendingPlanLookups[0].callback({ message: { mission_order_reference: "OM-001", allocations } });
	assert.equal(dialog.visible, true, "Multiple allocations must require an explicit selection");
	assert.match(dialog.options.fields[0].options, /ALLOC-001 \| VEH-001/);
	const staleDialog = dialog;
	frm.doc.logistics_plan = "FLP-002";
	handlers["Operational Task"].logistics_plan(frm);
	assert.equal(staleDialog.visible, false, "Changing plans must close an obsolete allocation dialog");
	staleDialog.options.primary_action({ allocation: "ALLOC-001 | VEH-001 | 2026-12-03 08:00 - 2026-12-03 12:00" });
	assert.equal(frm.doc.logistics_plan_allocation, "", "A stale dialog must not apply an allocation from the previous plan");
	assert.equal(pendingPlanLookups[1].args.plan_name, "FLP-002");
	frm.doc.logistics_plan = "FLP-001";
	handlers["Operational Task"].logistics_plan(frm);
	pendingPlanLookups[2].callback({ message: { mission_order_reference: "OM-001", allocations } });
	dialog.options.primary_action({ allocation: "ALLOC-001 | VEH-001 | 2026-12-03 08:00 - 2026-12-03 12:00" });
	await Promise.resolve();

	assert.equal(dialog.visible, false);
	assert.equal(frm.doc.logistics_plan_allocation, "ALLOC-001");
	assert.equal(frm.doc.logistics_allocation_title, allocations[0].allocation_title);
	assert.equal(frm.doc.mission_order_reference, "OM-001");
	assert.equal(frm.doc.vehicle, "VEH-001");
	assert.equal(frm.doc.driver, "DRV-001");
	assert.equal(frm.doc.equipment_operator, "DRV-002");
	assert.equal(frm.doc.project, "PROJECT-001");
	assert.equal(frm.doc.origin, "Site A");
	assert.equal(frm.doc.destination, "Site B");
	assert.equal(frm.doc.task_description, "Transport aggregates");

	// A -> B -> A with out-of-order responses must ignore the first A request.
	frm.doc.logistics_plan = "FLP-002";
	handlers["Operational Task"].logistics_plan(frm);
	frm.doc.logistics_plan = "FLP-001";
	handlers["Operational Task"].logistics_plan(frm);
	assert.equal(pendingPlanLookups[4].args.plan_name, "FLP-001");
	for (const fieldname of [
		"vehicle", "driver", "equipment_operator", "origin", "destination",
		"project", "task_description", "mission_order_reference",
		"logistics_plan_allocation", "logistics_allocation_title",
	]) {
		assert.equal(frm.doc[fieldname], "", `${fieldname} must not remain from the previous allocation`);
	}
	pendingPlanLookups[0].callback({ message: { mission_order_reference: "STALE-ORDER", allocations } });
	assert.equal(dialog.visible, false, "An obsolete A response must not open a dialog after A-B-A");
	assert.equal(frm.doc.mission_order_reference, "", "An obsolete A response must not restore its plan reference");
	pendingPlanLookups[4].callback({ message: { mission_order_reference: "OM-004", allocations } });
	assert.equal(dialog.visible, true, "Only the newest A response may open its allocation dialog");
	console.log("Operational Task logistics allocation selection tests passed.");
})().catch((error) => {
	console.error(error);
	process.exitCode = 1;
});
