frappe.ui.form.on('Tool Custody Voucher', {
	setup(frm) {
		frm.set_query('company', () => ({
			query: 'sotrama.tp.settings.search_companies_for_doctype',
			filters: { applicable_for: 'Tool Custody Voucher' },
		}));
	},
});
