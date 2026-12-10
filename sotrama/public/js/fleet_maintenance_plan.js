frappe.ui.form.on('Fleet Maintenance Plan', {
    setup(frm) {
        frm.set_query('vehicle', () => ({
            filters: { docstatus: 1, vehicle_status: ['not in', ['Retired', 'Scrapped']] },
        }));
        frm.set_query('job_type', () => ({ filters: { active: 1 } }));
    },

    vehicle(frm) {
        frm._vehicle_lookup_sequence = (frm._vehicle_lookup_sequence || 0) + 1;
        const requestSequence = frm._vehicle_lookup_sequence;
        const vehicle = frm.doc.vehicle;
        if (frm.doc.company) frm.set_value('company', '');
        if (!vehicle) return frm.set_value('company', '');
        return frappe.db.get_value('Fleet Vehicle', vehicle, 'company').then(({ message }) => {
            if (
                frm._vehicle_lookup_sequence === requestSequence &&
                message &&
                message.company &&
                frm.doc.vehicle === vehicle
            ) frm.set_value('company', message.company);
        });
    },

    refresh(frm) {
        const canWrite = !!frm.perm?.[0]?.write;
        if (frm.is_new() || frm.doc.docstatus !== 1) return;

        const updateStatus = (status) => frappe.call({
            method: 'sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan.update_fleet_maintenance_plan_status',
            args: { name: frm.doc.name, status },
        }).then(() => frm.reload_doc());

        if (frm.doc.status === 'Active') {
            if (canWrite) {
                frm.add_custom_button(__('Pause Schedule'), () => updateStatus('Paused'));
                frm.add_custom_button(__('Complete Schedule'), () => updateStatus('Completed'));
            }
        } else if (frm.doc.status === 'Paused') {
            if (canWrite) {
                frm.add_custom_button(__('Resume Schedule'), () => updateStatus('Active'));
                frm.add_custom_button(__('Complete Schedule'), () => updateStatus('Completed'));
            }
        } else if (frm.doc.next_schedule) {
            frm.add_custom_button(__('Open Next Schedule'), () => {
                frappe.set_route('Form', 'Fleet Maintenance Plan', frm.doc.next_schedule);
            });
        }
    },
});
