// Operational Task — company-scoped vehicle, driver and supervisor assignment.
function clearPreviousLogisticsAllocation(frm) {
    const previous = frm._logistics_allocation_values;
    frm._logistics_allocation_values = null;
    if (!previous) return;

    const updates = {};
    Object.entries(previous).forEach(([fieldname, value]) => {
        if (frm.doc[fieldname] === value) updates[fieldname] = '';
    });
    if (Object.keys(updates).length) frm.set_value(updates);
}

function clearOperationalTaskVehicleDefaults(frm) {
    const previous = frm._vehicle_defaults;
    frm._vehicle_defaults = null;
    if (!previous) return;

    const updates = {};
    if (previous.company && frm.doc.company === previous.company) updates.company = '';
    if (previous.driver && frm.doc.driver === previous.driver) updates.driver = '';
    if (Object.keys(updates).length) frm.set_value(updates);
}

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
        frm._vehicle_lookup_sequence = (frm._vehicle_lookup_sequence || 0) + 1;
        const requestSequence = frm._vehicle_lookup_sequence;
        frappe.db.get_value('Fleet Vehicle', vehicle, [
            'vehicle_status', 'primary_driver', 'company',
        ])
            .then(({ message }) => {
                if (
                    frm._vehicle_lookup_sequence === requestSequence &&
                    message &&
                    frm.doc.vehicle === vehicle &&
                    (!frm._vehicle_defaults || frm._vehicle_defaults.vehicle !== vehicle)
                ) {
                    frm._vehicle_defaults = {
                        vehicle,
                        company: frm.doc.company === message.company ? message.company : null,
                        driver: frm.doc.driver === message.primary_driver ? message.primary_driver : null,
                    };
                }
                if (
                    frm._vehicle_lookup_sequence === requestSequence &&
                    message &&
                    frm.doc.vehicle === vehicle &&
                    ['Out of Service', 'Under Repair', 'Retired', 'Scrapped'].includes(message.vehicle_status)
                ) {
                    frappe.msgprint({
                        title: __('Warning'),
                        indicator: 'orange',
                        message: __('Vehicle {0} is {1}.', [frm.doc.vehicle, message.vehicle_status]),
                    });
                }
            });
    },

    vehicle(frm) {
        frm._vehicle_lookup_sequence = (frm._vehicle_lookup_sequence || 0) + 1;
        const requestSequence = frm._vehicle_lookup_sequence;
        const vehicle = frm.doc.vehicle;
        if (frm._vehicle_defaults?.vehicle !== vehicle) clearOperationalTaskVehicleDefaults(frm);
        if (frm.doc.company) frm.set_value('company', '');
        if (!frm.doc.vehicle) {
            return frm.set_value('company', '');
        }
        return frappe.db.get_value('Fleet Vehicle', vehicle, [
            'primary_driver', 'vehicle_status', 'company',
        ])
            .then(({ message }) => {
                if (
                    frm._vehicle_lookup_sequence !== requestSequence ||
                    !message ||
                    frm.doc.vehicle !== vehicle
                ) return;
                const updates = {};
                const defaults = { vehicle };
                if (message.company) {
                    updates.company = message.company;
                    defaults.company = message.company;
                }
                if (message.primary_driver && !frm.doc.driver) {
                    updates.driver = message.primary_driver;
                    defaults.driver = message.primary_driver;
                }
                frm._vehicle_defaults = defaults;
                if (Object.keys(updates).length) frm.set_value(updates);
                if (['Out of Service', 'Under Repair', 'Retired', 'Scrapped'].includes(message.vehicle_status)) {
                    frappe.msgprint(__('Vehicle is {0}.', [message.vehicle_status]));
                }
            });
    },

    logistics_plan(frm) {
        frm._logistics_plan_request_sequence = (frm._logistics_plan_request_sequence || 0) + 1;
        const requestSequence = frm._logistics_plan_request_sequence;
        clearPreviousLogisticsAllocation(frm);
        if (frm._logistics_allocation_dialog) {
            frm._logistics_allocation_dialog.hide();
            frm._logistics_allocation_dialog = null;
        }
        frm.set_value('logistics_plan_allocation', '');
        frm.set_value('logistics_allocation_title', '');
        frm.set_value('logistics_visa_by', '');
        frm.set_value('logistics_visa_at', '');
        if (!frm.doc.logistics_plan) return;

        const selectedPlan = frm.doc.logistics_plan;
        frappe.call({
            method: 'sotrama.tp.doctype.operational_task.operational_task.get_logistics_plan_allocations',
            args: { plan_name: selectedPlan },
            callback: (response) => {
                if (
                    frm._logistics_plan_request_sequence !== requestSequence ||
                    frm.doc.logistics_plan !== selectedPlan
                ) return;
                const plan = response.message || {};
                const allocations = plan.allocations || [];
                const planReference = plan.mission_order_reference || '';
                frm._logistics_allocation_values = {
                    mission_order_reference: planReference,
                };
                frm.set_value('mission_order_reference', planReference);
                if (!allocations.length) {
                    frappe.msgprint(__('No available allocations remain in this Fleet Logistics Plan.'));
                    return;
                }

                const applyAllocation = (allocation) => {
                    if (
                        frm._logistics_plan_request_sequence !== requestSequence ||
                        frm.doc.logistics_plan !== selectedPlan
                    ) return;
                    const allocationValues = {
                        vehicle: allocation.fleet_vehicle,
                        driver: allocation.chauffeur || '',
                        equipment_operator: allocation.equipment_operator || '',
                        origin: allocation.origin || '',
                        destination: allocation.destination || '',
                        project: allocation.project || '',
                        task_description: allocation.service_description || '',
                        mission_order_reference: plan.mission_order_reference || '',
                    };
                    frm._logistics_allocation_values = allocationValues;
                    frm.set_value({
                        ...allocationValues,
                        logistics_plan_allocation: allocation.name,
                        logistics_allocation_title: allocation.allocation_title,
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
                        if (
                            frm._logistics_plan_request_sequence !== requestSequence ||
                            frm.doc.logistics_plan !== selectedPlan
                        ) {
                            dialog.hide();
                            if (frm._logistics_allocation_dialog === dialog) {
                                frm._logistics_allocation_dialog = null;
                            }
                            return;
                        }
                        const allocationName = values.allocation.split(' | ', 1)[0];
                        const allocation = allocations.find((row) => row.name === allocationName);
                        if (allocation) applyAllocation(allocation);
                        dialog.hide();
                        if (frm._logistics_allocation_dialog === dialog) {
                            frm._logistics_allocation_dialog = null;
                        }
                    },
                });
                frm._logistics_allocation_dialog = dialog;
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
