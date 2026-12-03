// Operational Task — company-scoped vehicle, driver and supervisor assignment.
const isBlankMeterReading = (value) => value == null || value === '';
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
        frappe.db.get_value('Vehicle', vehicle, [
            'vehicle_status', 'current_engine_hours',
        ])
            .then(({ message }) => {
                if (message && frm.is_new() && frm.doc.vehicle === vehicle
                    && !isBlankMeterReading(message.current_engine_hours)
                    && isBlankMeterReading(frm.doc.start_engine_hours)) {
                    frm.set_value('start_engine_hours', message.current_engine_hours);
                }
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
        return frappe.db.get_value('Vehicle', vehicle, [
            'primary_driver', 'vehicle_status', 'company', 'current_engine_hours',
        ])
            .then(({ message }) => {
                if (!message || frm.doc.vehicle !== vehicle) return;
                if (message.primary_driver && !frm.doc.driver) {
                    frm.set_value('driver', message.primary_driver);
                }
                if (message.company) frm.set_value('company', message.company);
                if (!isBlankMeterReading(message.current_engine_hours)
                    && isBlankMeterReading(frm.doc.start_engine_hours)) {
                    frm.set_value('start_engine_hours', message.current_engine_hours);
                }
                if (['Out of Service', 'Under Repair', 'Retired', 'Scrapped'].includes(message.vehicle_status)) {
                    frappe.msgprint(__('Vehicle is {0}.', [message.vehicle_status]));
                }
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
