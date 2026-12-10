frappe.ui.form.on('Equipment Register Printout', {
	setup(frm) {
		frm.set_query('company', () => ({
			query: 'sotrama.tp.settings.search_companies_for_doctype',
			filters: { applicable_for: 'Equipment Register Printout' },
		}));
	},
});
