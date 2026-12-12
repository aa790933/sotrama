// Maintenance Job Card — clear child-row actions and live cost summaries.
(() => {
    const isBlank = (value) => value == null || value === '';
    const updateTotals = (frm) => {
        const amount = (value) => frappe.utils.flt(value);
        const estimatedParts = (frm.doc.parts_used || []).reduce(
            (total, row) => total + amount(row.amount),
            0,
        );
        const totalLabour = (frm.doc.labour_lines || []).reduce(
            (total, row) => total + amount(row.amount),
            0,
        );
        const totalOther = (frm.doc.other_costs || []).reduce(
            (total, row) => total + amount(row.amount),
            0,
        );

        return frm.set_value({
            estimated_parts_cost: estimatedParts,
            total_labour_cost: totalLabour,
            total_other_cost: totalOther,
            estimated_total_cost: estimatedParts + totalLabour + totalOther,
            total_cost: amount(frm.doc.total_parts_cost) + totalLabour + totalOther,
        });
    };

    const updateRowAmount = (frm, cdt, cdn, quantityField) => {
        const row = locals[cdt][cdn];
        const lineAmount = frappe.utils.flt(row[quantityField]) * frappe.utils.flt(row.rate);
        return frappe.model.set_value(cdt, cdn, 'amount', lineAmount).then(() => updateTotals(frm));
    };

    const updateEngineHoursAfterRequirement = (frm) => {
        const schedule = frm.doc.maintenance_schedule;
        if (!schedule) {
            frm.set_df_property?.('engine_hours_after', 'reqd', 0);
            return;
        }
        const jobNature = frm.doc.job_nature;
        frm._engine_hours_req_sequence = (frm._engine_hours_req_sequence || 0) + 1;
        const requestSequence = frm._engine_hours_req_sequence;
        const isCurrent = () => frm._engine_hours_req_sequence === requestSequence
            && frm.doc.maintenance_schedule === schedule
            && frm.doc.job_nature === jobNature;
        return frappe.db.get_value('Fleet Maintenance Plan', schedule, ['schedule_type'])
            .then(({ message }) => {
                if (!isCurrent() || !message) return;
                const required = message.schedule_type === 'Operating Hours'
                    && jobNature === 'Scheduled Service';
                frm.set_df_property('engine_hours_after', 'reqd', required ? 1 : 0);
            })
            .catch(() => {
                if (!isCurrent()) return;
                frappe.show_alert({
                    message: __('Unable to confirm the maintenance schedule type. Engine Hours After will be checked again on save.'),
                    indicator: 'orange',
                });
            });
    };

frappe.ui.form.on('Maintenance Job Card', {
    setup(frm) {
        frm.set_query('vehicle', () => ({
            filters: { docstatus: 1, vehicle_status: ['not in', ['Retired', 'Scrapped']] },
        }));
        frm.set_query('maintenance_schedule', () => ({
            filters: Object.assign(
                { status: 'Active', docstatus: 1 },
                frm.doc.vehicle ? { vehicle: frm.doc.vehicle } : {},
                frm.doc.job_type ? { job_type: frm.doc.job_type } : {},
            ),
        }));
        frm.set_query('job_type', () => ({ filters: { active: 1 } }));
        frm.set_query('item', 'parts_used', () => ({ filters: { is_stock_item: 1, disabled: 0 } }));
        frm.set_query('mechanic', 'labour_lines', () => ({
            query: 'sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.search_workshop_employees',
            filters: {
                company: frm.doc.company || '',
                target_doctype: 'Maintenance Job Card',
            },
        }));
    },

    vehicle(frm) {
        if (!frm.doc.vehicle) return;
        const vehicle = frm.doc.vehicle;
        const costCenterBeforeLookup = frm.doc.cost_center;
        const odometerBeforeLookup = frm.doc.odometer_before;
        const engineHoursBeforeLookup = frm.doc.engine_hours_before;

        frm.set_value('maintenance_schedule', '');

        return frappe.db.get_value('Fleet Vehicle', vehicle, [
            'company', 'cost_center', 'current_odometer', 'current_engine_hours',
        ]).then(({ message }) => {
            if (!message || frm.doc.vehicle !== vehicle) return;
            if (message.company) frm.set_value('company', message.company);
            if (message.cost_center && frm.doc.cost_center === costCenterBeforeLookup) {
                frm.set_value('cost_center', message.cost_center);
            }
            if (!isBlank(message.current_odometer) && frm.doc.odometer_before === odometerBeforeLookup) {
                frm.set_value('odometer_before', message.current_odometer);
            }
            if (!isBlank(message.current_engine_hours) && frm.doc.engine_hours_before === engineHoursBeforeLookup) {
                frm.set_value('engine_hours_before', message.current_engine_hours);
            }
        });
    },

    job_type(frm) {
        if (frm.doc.maintenance_schedule) frm.set_value('maintenance_schedule', '');
    },

    job_nature(frm) {
        return updateEngineHoursAfterRequirement(frm);
    },

    maintenance_schedule(frm) {
        return updateEngineHoursAfterRequirement(frm);
    },

    refresh: function(frm) {
        updateEngineHoursAfterRequirement(frm);
        // A saved draft needs write permission; create permission applies only
        // while the document is still new. Do not show add-row actions that the
        // user cannot save on an existing draft.
        const canEdit = frm.is_new()
            ? !!frm.perm?.[0]?.create
            : !!frm.perm?.[0]?.write;
        if (frm.doc.docstatus === 0 && canEdit) {
            const addRow = (fieldname, description) => {
                frm.add_child(fieldname);
                frm.refresh_field(fieldname);
                frappe.show_alert({
                    message: __('A new row was added. {0}', [description]),
                    indicator: 'blue',
                });
            };

            frm.add_custom_button(
                __('Add Spare Part (Item)'),
                () => addRow('parts_used', __('Select a stock Item and enter its quantity and rate.')),
                __('Add Entry'),
            );
            frm.add_custom_button(
                __('Add Mechanic (Employee)'),
                () => addRow('labour_lines', __('Select an active Employee and enter time spent. Hourly rate is optional.')),
                __('Add Entry'),
            );
            frm.add_custom_button(
                __('Add Other Cost'),
                () => addRow('other_costs', __('Enter a cost description, category and amount.')),
                __('Add Entry'),
            );
        }

        const canApproveReturnToService = frappe.user?.has_role?.('Fleet Manager')
            || frappe.user?.has_role?.('System Manager');
        if (
            frm.doc.docstatus === 0
            && frm.doc.status === 'Completed'
            && (
                frm.doc.functional_test_result === 'Satisfactory'
                || (
                    frm.doc.functional_test_result === 'Not Applicable'
                    && !!(frm.doc.functional_test_notes || '').trim()
                )
            )
            && frm.doc.return_to_service_status === 'Pending'
            && canApproveReturnToService
            && !!frm.perm?.[0]?.write
        ) {
            frm.add_custom_button(__('Approve Return to Service'), () => {
                frappe.confirm(
                    __('Approve this completed Job Card for Return to Service?'),
                    () => frappe.call({
                        method: 'sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.approve_return_to_service',
                        args: { job_card_name: frm.doc.name },
                        callback: () => frm.reload_doc(),
                    }),
                );
            });
        }

        // Auto-fill the arrival meter readings from the selected vehicle.
        if (frm.is_new() && frm.doc.vehicle
            && (isBlank(frm.doc.odometer_before) || isBlank(frm.doc.engine_hours_before))) {
            const vehicle = frm.doc.vehicle;
            frappe.db.get_value('Fleet Vehicle', vehicle, [
                'current_odometer', 'current_engine_hours',
            ]).then(({ message }) => {
                if (!message || frm.doc.vehicle !== vehicle) return;
                if (!isBlank(message.current_odometer) && isBlank(frm.doc.odometer_before)) {
                    frm.set_value('odometer_before', message.current_odometer);
                }
                if (!isBlank(message.current_engine_hours) && isBlank(frm.doc.engine_hours_before)) {
                    frm.set_value('engine_hours_before', message.current_engine_hours);
                }
            });
        }
    },

    odometer_before: function(frm) {
        if (!isBlank(frm.doc.odometer_after) && !isBlank(frm.doc.odometer_before)) {
            if (frm.doc.odometer_after < frm.doc.odometer_before) {
                frappe.msgprint(__('Odometer After cannot be less than Odometer Before'));
                frm.set_value('odometer_after', '');
            }
        }
    },

    odometer_after: function(frm) {
        if (!isBlank(frm.doc.odometer_before) && !isBlank(frm.doc.odometer_after)) {
            if (frm.doc.odometer_after < frm.doc.odometer_before) {
                frappe.msgprint(__('Odometer After cannot be less than Odometer Before'));
                frm.set_value('odometer_after', '');
            }
        }
    },

    engine_hours_before(frm) {
        if (frm.doc.engine_hours_after != null && frm.doc.engine_hours_before != null
            && frm.doc.engine_hours_after < frm.doc.engine_hours_before) {
            frappe.msgprint(__('Engine Hours After cannot be less than Engine Hours Before'));
            frm.set_value('engine_hours_after', '');
        }
    },

    engine_hours_after(frm) {
        if (frm.doc.engine_hours_after != null && frm.doc.engine_hours_before != null
            && frm.doc.engine_hours_after < frm.doc.engine_hours_before) {
            frappe.msgprint(__('Engine Hours After cannot be less than Engine Hours Before'));
            frm.set_value('engine_hours_after', '');
        }
    },

    before_submit: function(frm) {
        // Estimated parts values never replace the actual Stock Entry valuation.
        return updateTotals(frm);
    }
});

frappe.ui.form.on('Job Card Part', {
    parts_used_remove(frm) {
        return updateTotals(frm);
    },
    parts_used_delete(frm) {
        return updateTotals(frm);
    },
    quantity(frm, cdt, cdn) {
        return updateRowAmount(frm, cdt, cdn, 'quantity');
    },
    rate(frm, cdt, cdn) {
        return updateRowAmount(frm, cdt, cdn, 'quantity');
    },
});

frappe.ui.form.on('Job Card Labour', {
    labour_lines_remove(frm) {
        return updateTotals(frm);
    },
    labour_lines_delete(frm) {
        return updateTotals(frm);
    },
    mechanic(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.mechanic) {
            return frappe.model.set_value(cdt, cdn, 'mechanic_name', '');
        }
        const mechanic = row.mechanic;
        const company = frm.doc.company;

        return frappe.call({
            method: 'sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.get_workshop_employee_name',
            args: { employee: mechanic, company },
        }).then(({ message }) => {
            if (message && row.mechanic === mechanic && frm.doc.company === company) {
                return frappe.model.set_value(cdt, cdn, 'mechanic_name', message);
            }
        });
    },
    hours(frm, cdt, cdn) {
        return updateRowAmount(frm, cdt, cdn, 'hours');
    },
    rate(frm, cdt, cdn) {
        return updateRowAmount(frm, cdt, cdn, 'hours');
    },
});

frappe.ui.form.on('Job Card Other Cost', {
    other_costs_remove(frm) {
        return updateTotals(frm);
    },
    other_costs_delete(frm) {
        return updateTotals(frm);
    },
    amount(frm) {
        return updateTotals(frm);
    },
});
})();
