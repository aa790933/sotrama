frappe.ui.form.on("Vehicle Meter Reading", {
	setup(frm) {
		frm.set_query("correction_of", () => {
			const filters = {
				docstatus: 1,
				superseded_by: ["is", "not set"],
			};
			if (!frm.doc.vehicle || !frm.doc.meter_type) {
				filters.name = ["=", ""];
			} else {
				filters.vehicle = frm.doc.vehicle;
				filters.meter_type = frm.doc.meter_type;
			}
			return { filters };
		});
	},

	onload(frm) {
		if (frm.is_new() && frm.doc.entry_mode === "Manual Reading" && !frm.doc.reading_datetime) {
			frm.set_value("reading_datetime", frappe.datetime.now_datetime());
		}
	},

	entry_mode(frm) {
		if (frm.doc.entry_mode === "Manual Reading" && !frm.doc.reading_datetime) {
			frm.set_value("reading_datetime", frappe.datetime.now_datetime());
		}
	},

	correction_of(frm) {
		frm._correction_lookup_sequence = (frm._correction_lookup_sequence || 0) + 1;
		const requestSequence = frm._correction_lookup_sequence;
		const correctionOf = frm.doc.correction_of;
		if (!correctionOf) {
			return frm.set_value("reading_datetime", "");
		}

			return frappe.db.get_value("Vehicle Meter Reading", correctionOf, [
			"vehicle", "company", "meter_type", "reading_datetime", "docstatus", "superseded_by",
		]).then((result) => {
				if (
					frm._correction_lookup_sequence !== requestSequence ||
					frm.doc.correction_of !== correctionOf
				) return;
			const original = result.message;
			if (
				!original ||
				original.docstatus !== 1 ||
				original.superseded_by ||
				original.vehicle !== frm.doc.vehicle ||
				original.meter_type !== frm.doc.meter_type
			) {
				frappe.msgprint(__(
					"Only an active reading for the same Vehicle and meter can be corrected."
				));
				frm.set_value("correction_of", "");
				return;
			}
			frm._setting_correction_reference = true;
			return frm.set_value({
				vehicle: original.vehicle,
				company: original.company,
				meter_type: original.meter_type,
				reading_datetime: original.reading_datetime,
			}).finally(() => {
				frm._setting_correction_reference = false;
			});
			}).catch(() => {
				if (
					frm._correction_lookup_sequence !== requestSequence ||
					frm.doc.correction_of !== correctionOf
				) return;
				frappe.show_alert({
					message: __('Unable to verify the selected reading. Check your connection and try again.'),
					indicator: 'orange',
				});
		});
	},

	vehicle(frm) {
		if (
			!frm._setting_correction_reference &&
			frm.doc.entry_mode === "Manual Correction" &&
			frm.doc.correction_of
		) {
			frm._correction_lookup_sequence = (frm._correction_lookup_sequence || 0) + 1;
			frm.set_value({ correction_of: "", reading_datetime: "" });
		}
	},

	meter_type(frm) {
		if (
			!frm._setting_correction_reference &&
			frm.doc.entry_mode === "Manual Correction" &&
			frm.doc.correction_of
		) {
			frm._correction_lookup_sequence = (frm._correction_lookup_sequence || 0) + 1;
			frm.set_value({ correction_of: "", reading_datetime: "" });
		}
	},
});
