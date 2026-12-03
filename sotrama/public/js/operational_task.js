// Operational Task — company-scoped vehicle, driver and supervisor assignment.
frappe.ui.form.on('Operational Task', {
    setup(frm) {
        frm.set_query('vehicle', () => ({
            filters: {
                docstatus: 1,
                vehicle_status: ['not in', ['Out of Service', 'Under Repair', 'Retired', 'Scrapped']],
            },
        }));
        frm.set_query('driver', () => {
            const filters = { status: 'Active', docstatus: 1 };
            if (frm.doc.company) filters.company = frm.doc.company;
            return { filters };
        });
        frm.set_query('equipment_operator', () => {
            const filters = { status: 'Active', docstatus: 1 };
            if (frm.doc.company) filters.company = frm.doc.company;
            return { filters };
        });
        frm.set_query('logistics_plan', () => {
            const filters = { docstatus: 1, status: 'Approved' };
            if (frm.doc.company) filters.company = frm.doc.company;
            return { filters };
        });
        frm.set_query('supervisor', () => ({
            query: 'sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.search_workshop_employees',
            filters: {
                company: frm.doc.company || '',
                target_doctype: 'Operational Task',
            },
        }));
    },

    refresh(frm) {
        if (!frm.doc.vehicle) return;
        const vehicle = frm.doc.vehicle;
        frappe.db.get_value('Fleet Vehicle', vehicle, [
            'vehicle_status',
        ])
            .then(({ message }) => {
                if (message && frm.doc.vehicle === vehicle && ['Out of Service', 'Under Repair', 'Retired', 'Scrapped'].includes(message.vehicle_status)) {
                    frappe.msgprint({
                        title: __('Warning'),
                        indicator: 'orange',
                        message: __('Vehicle {0} is {1}.', [frm.doc.vehicle, message.vehicle_status]),
                    });
                }
            });
    },

    vehicle(frm) {
        if (!frm.doc.vehicle) {
            return frm.set_value('company', '');
        }
        const vehicle = frm.doc.vehicle;
        return frappe.db.get_value('Fleet Vehicle', vehicle, [
            'primary_driver', 'vehicle_status', 'company',
        ])
            .then(({ message }) => {
                if (!message || frm.doc.vehicle !== vehicle) return;
                if (message.primary_driver && !frm.doc.driver) {
                    frm.set_value('driver', message.primary_driver);
                }
                if (message.company) frm.set_value('company', message.company);
                if (['Out of Service', 'Under Repair', 'Retired', 'Scrapped'].includes(message.vehicle_status)) {
                    frappe.msgprint(__('Vehicle is {0}.', [message.vehicle_status]));
                }
            });
    },

    logistics_plan(frm) {
        frm.set_value('logistics_plan_allocation', '');
        frm.set_value('logistics_allocation_title', '');
        if (!frm.doc.logistics_plan) return;

        const selectedPlan = frm.doc.logistics_plan;
        frappe.call({
            method: 'sotrama.tp.doctype.operational_task.operational_task.get_logistics_plan_allocations',
            args: { plan_name: selectedPlan },
            callback: (response) => {
                if (frm.doc.logistics_plan !== selectedPlan) return;
                const plan = response.message || {};
                const allocations = plan.allocations || [];
                frm.set_value('mission_order_reference', plan.mission_order_reference || '');
                if (!allocations.length) {
                    frappe.msgprint(__('No available allocations remain in this Fleet Logistics Plan.'));
                    return;
                }

                const applyAllocation = (allocation) => {
                    frm.set_value('logistics_plan_allocation', allocation.name);
                    frm.set_value('logistics_allocation_title', allocation.allocation_title);
                    frm.set_value('vehicle', allocation.fleet_vehicle).then(() => {
                        frm.set_value('driver', allocation.chauffeur || '');
                        frm.set_value('equipment_operator', allocation.equipment_operator || '');
                        frm.set_value('origin', allocation.origin || '');
                        frm.set_value('destination', allocation.destination || '');
                        frm.set_value('project', allocation.project || '');
                        frm.set_value('task_description', allocation.service_description || '');
                    });
                };

                if (allocations.length === 1) {
                    applyAllocation(allocations[0]);
                    return;
                }

                const dialog = new frappe.ui.Dialog({
                    title: __('Select Planned Allocation'),
                    fields: [{
                        fieldtype: 'Select',
                        fieldname: 'allocation',
                        label: __('Planned Allocation'),
                        options: allocations.map((allocation) => (
                            `${allocation.name} | ${allocation.allocation_title}`
                        )).join('\n'),
                        reqd: 1,
                    }],
                    primary_action_label: __('Select'),
                    primary_action(values) {
                        const allocationName = values.allocation.split(' | ', 1)[0];
                        const allocation = allocations.find((row) => row.name === allocationName);
                        if (allocation) applyAllocation(allocation);
                        dialog.hide();
                    },
                });
                dialog.show();
            },
        });
    },

    start_odometer(frm) {
        if (frm.doc.start_odometer != null && frm.doc.end_odometer != null) {
            frm.set_value('distance_covered', frm.doc.end_odometer - frm.doc.start_odometer);
        }
    },

    end_odometer(frm) {
        if (frm.doc.start_odometer != null && frm.doc.end_odometer != null) {
            frm.set_value('distance_covered', frm.doc.end_odometer - frm.doc.start_odometer);
        }
    },

    start_engine_hours(frm) {
        if (frm.doc.start_engine_hours != null && frm.doc.end_engine_hours != null
            && frm.doc.end_engine_hours < frm.doc.start_engine_hours) {
            frappe.msgprint(__('End Engine Hours cannot be less than Start Engine Hours.'));
            frm.set_value('end_engine_hours', '');
        }
    },

    end_engine_hours(frm) {
        if (frm.doc.start_engine_hours != null && frm.doc.end_engine_hours != null
            && frm.doc.end_engine_hours < frm.doc.start_engine_hours) {
            frappe.msgprint(__('End Engine Hours cannot be less than Start Engine Hours.'));
            frm.set_value('end_engine_hours', '');
        }
    },
});
