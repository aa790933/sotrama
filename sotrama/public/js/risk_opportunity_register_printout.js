frappe.ui.form.on('Risk Opportunity Register Printout', {
	setup(frm) {
		frm.set_query('company', () => ({
			query: 'sotrama.tp.settings.search_companies_for_doctype',
			filters: { applicable_for: 'Risk Opportunity Register Printout' },
		}));
	},
});
