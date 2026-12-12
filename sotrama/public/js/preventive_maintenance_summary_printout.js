frappe.ui.form.on('Preventive Maintenance Summary Printout', {
	setup(frm) {
		frm.set_query('vehicle', () => ({
			filters: { docstatus: 1 },
		}));
	},
});
