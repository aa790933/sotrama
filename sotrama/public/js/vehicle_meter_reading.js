frappe.ui.form.on("Vehicle Meter Reading", {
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
		const correctionOf = frm.doc.correction_of;
		if (!correctionOf) return;

		frappe.db.get_value("Vehicle Meter Reading", correctionOf, "reading_datetime").then((result) => {
			if (frm.doc.correction_of !== correctionOf) return;
			if (result.message?.reading_datetime) {
				frm.set_value("reading_datetime", result.message.reading_datetime);
			}
		});
	},
});
