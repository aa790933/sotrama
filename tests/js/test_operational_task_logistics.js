const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const handlers = {};
let dialog;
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
		assert.equal(JSON.stringify(args), JSON.stringify({ plan_name: "FLP-001" }));
		callback({ message: { mission_order_reference: "OM-001", allocations } });
	},
	msgprint(message) { throw new Error(message); },
};

vm.runInNewContext(fs.readFileSync("sotrama/public/js/operational_task.js", "utf8"), {
	frappe,
	__: (value) => value,
});

function makeForm() {
	return {
		doc: { company: "COMPANY-A", logistics_plan: "FLP-001" },
		queries: {},
		set_query(fieldname, callback) { this.queries[fieldname] = callback; },
		set_value(fieldname, value) {
			this.doc[fieldname] = value;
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
	assert.equal(dialog.visible, true, "Multiple allocations must require an explicit selection");
	assert.match(dialog.options.fields[0].options, /ALLOC-001 \| VEH-001/);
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
	console.log("Operational Task logistics allocation selection tests passed.");
})().catch((error) => {
	console.error(error);
	process.exitCode = 1;
});
