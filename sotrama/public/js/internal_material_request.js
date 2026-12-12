frappe.ui.form.on('Internal Material Request', {
	setup(frm) {
		frm.set_query('material_request', () => ({
			filters: { docstatus: 0 },
		}));
	},
});
