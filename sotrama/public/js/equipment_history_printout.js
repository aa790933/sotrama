frappe.ui.form.on('Equipment History Printout', {
	setup(frm) {
		frm.set_query('vehicle', () => ({
			filters: { docstatus: 1 },
		}));
	},
});
