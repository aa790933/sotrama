frappe.ui.form.on('Fleet Logistics Plan', {
    setup(frm) {
        frm.set_query('company', () => ({
            query: 'sotrama.tp.settings.search_companies_for_doctype',
            filters: { applicable_for: 'Fleet Logistics Plan' },
        }));
        frm.set_query('fleet_vehicle', 'allocations', () => ({
            filters: {
                company: frm.doc.company,
                docstatus: 1,
                vehicle_status: ['not in', ['Out of Service', 'Under Repair', 'Retired', 'Scrapped']],
            },
        }));

        frm.set_query('project', () => {
            const filters = {};
            if (frm.doc.company) filters.company = frm.doc.company;
            return { filters };
        });

        const activeDriverFilters = () => ({
            filters: {
                company: frm.doc.company,
                status: 'Active',
                docstatus: 1,
            },
        });
        frm.set_query('chauffeur', 'allocations', activeDriverFilters);
        frm.set_query('equipment_operator', 'allocations', activeDriverFilters);

        frm.set_query('project', 'allocations', () => {
            const filters = { company: frm.doc.company };
            if (frm.doc.project) filters.project = frm.doc.project;
            return { filters };
        });
        frm.set_query('cost_center', 'allocations', () => ({
            filters: {
                company: frm.doc.company,
                is_group: 0,
                disabled: 0,
            },
        }));
    },
});
