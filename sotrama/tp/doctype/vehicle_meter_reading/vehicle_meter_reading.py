"""Immutable, company-scoped history for vehicle and equipment meters."""

import hashlib

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_datetime, now_datetime

SOURCE_TYPE_DOCTYPES = {
    "Opening Reading": "Fleet Vehicle",
    "Operational Task": "Operational Task",
    "Maintenance Job Card": "Maintenance Job Card",
    "Vehicle Inspection": "Vehicle Inspection",
}
MANUAL_ENTRY_TYPES = {"Manual Reading", "Manual Correction"}
METER_FIELDNAMES = {
    "Odometer": "current_odometer",
    "Engine Hours": "current_engine_hours",
}
MANUAL_READING_ROLES = {"System Manager", "Fleet Manager"}


def _reading_event_sort_key(reading_datetime, event_order, name):
    """Order meter events at the precision users can enter in Desk (seconds)."""
    return (
        get_datetime(reading_datetime).replace(microsecond=0),
        event_order or name,
    )


def get_meter_reading_at(vehicle, meter_type, reading_datetime):
    """Return the latest active approved meter event at or before a timestamp."""
    if meter_type not in METER_FIELDNAMES:
        frappe.throw(_("Select a valid meter type."))

    cutoff = get_datetime(reading_datetime).replace(microsecond=0)
    rows = frappe.get_all(
        "Vehicle Meter Reading",
        filters={
            "vehicle": vehicle,
            "meter_type": meter_type,
            "docstatus": 1,
        },
        fields=["name", "reading", "reading_datetime", "event_order", "superseded_by"],
    )
    eligible = [
        row
        for row in rows
        if not row.superseded_by
        and get_datetime(row.reading_datetime).replace(microsecond=0) <= cutoff
    ]
    return max(
        eligible,
        key=lambda row: _reading_event_sort_key(
            row.reading_datetime, row.event_order, row.name
        ),
        default=None,
    )


def preserve_meter_history_on_source_cancel(doc, method=None):
    """Allow a source to be cancelled without deleting its physical meter event."""
    ignored = list(doc.get("ignore_linked_doctypes") or [])
    if "Vehicle Meter Reading" not in ignored:
        ignored.append("Vehicle Meter Reading")
    doc.ignore_linked_doctypes = ignored


def _get_source_key(source_type, source_document, meter_type):
    value = f"{source_type}\0{source_document}\0{meter_type}"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def record_vehicle_meter_reading(
    *,
    vehicle,
    meter_type,
    reading,
    reading_datetime,
    source_type,
    source_doctype,
    source_document,
    company=None,
    entry_reason=None,
):
    """Create one idempotent reading from a submitted Fleet source document."""
    if reading in (None, ""):
        return None
    if meter_type not in METER_FIELDNAMES:
        frappe.throw(_("Select a valid meter type."))
    expected_doctype = SOURCE_TYPE_DOCTYPES.get(source_type)
    if expected_doctype != source_doctype:
        frappe.throw(_("The meter reading source type is invalid."))

    vehicle_doc = frappe.get_doc("Fleet Vehicle", vehicle, for_update=True)
    if vehicle_doc.docstatus != 1:
        frappe.throw(_("Meter readings can only be recorded for a submitted Vehicle."))
    if company and company != vehicle_doc.company:
        frappe.throw(_("Meter reading Company must match its Vehicle Company."))

    from sotrama.tp.settings import validate_company_access

    validate_company_access(vehicle_doc.company, "Fleet Vehicle")

    source_doc = frappe.get_doc(source_doctype, source_document)
    if source_doc.docstatus != 1:
        frappe.throw(_("A meter reading source must be submitted."))
    source_vehicle = source_doc.name if source_doctype == "Fleet Vehicle" else source_doc.get("vehicle")
    if source_vehicle != vehicle or source_doc.get("company") != vehicle_doc.company:
        frappe.throw(
            _("Meter reading source must belong to the selected Vehicle Company.")
        )

    source_key = _get_source_key(source_type, source_document, meter_type)
    existing = frappe.db.get_value(
        "Vehicle Meter Reading",
        {"source_key": source_key},
        ["name", "reading", "reading_datetime"],
        as_dict=True,
        for_update=True,
    )
    if existing:
        if flt(existing.reading) != flt(reading) or get_datetime(
            existing.reading_datetime
        ) != get_datetime(reading_datetime):
            frappe.throw(
                _(
                    "This source already has a different {0} reading. Submit a controlled correction instead."
                ).format(meter_type)
            )
        existing_doc = frappe.get_doc("Vehicle Meter Reading", existing.name)
        if existing_doc.docstatus == 0:
            previous_flag = frappe.flags.get("in_vehicle_meter_reading_creation")
            frappe.flags.in_vehicle_meter_reading_creation = True
            try:
                existing_doc.flags.ignore_permissions = True
                existing_doc.submit()
            finally:
                frappe.flags.in_vehicle_meter_reading_creation = previous_flag
        elif existing_doc.docstatus != 1:
            frappe.throw(
                _("This source is linked to a non-active meter reading record.")
            )
        return existing_doc

    previous_flag = frappe.flags.get("in_vehicle_meter_reading_creation")
    frappe.flags.in_vehicle_meter_reading_creation = True
    try:
        meter_reading = frappe.new_doc("Vehicle Meter Reading")
        meter_reading.update(
            {
                "vehicle": vehicle,
                "company": vehicle_doc.company,
                "meter_type": meter_type,
                "reading": reading,
                "reading_datetime": reading_datetime,
                "source_type": source_type,
                "source_doctype": source_doctype,
                "source_document": source_document,
                "entry_reason": entry_reason,
                "source_key": source_key,
            }
        )
        meter_reading.insert(ignore_permissions=True)
        meter_reading.flags.ignore_permissions = True
        meter_reading.submit()
        return meter_reading
    finally:
        frappe.flags.in_vehicle_meter_reading_creation = previous_flag


class VehicleMeterReading(Document):
    def before_validate(self):
        self._set_source_and_company()

    def validate(self):
        self._validate_immutable_history()
        self._validate_system_fields()
        self._validate_reading()
        self._validate_source()
        self._set_source_key()

    def on_submit(self):
        self._apply_submitted_reading()

    def before_cancel(self):
        frappe.throw(
            _(
                "Approved meter readings cannot be cancelled. Submit a replacement correction with a reason instead."
            )
        )

    def on_trash(self):
        if self.docstatus != 0:
            frappe.throw(_("Submitted meter readings are permanent audit records."))

    def _set_source_and_company(self):
        internal_creation = frappe.flags.get("in_vehicle_meter_reading_creation")

        manual_entry = not internal_creation and self.entry_mode in MANUAL_ENTRY_TYPES
        if manual_entry:
            # Select fields default to their first option on new documents. The
            # explicit manual entry mode must take precedence over that default.
            self.source_type = self.entry_mode

        if self.source_type in SOURCE_TYPE_DOCTYPES:
            previous = self.get_doc_before_save()
            if not internal_creation and not (previous and previous.docstatus == 1):
                frappe.throw(
                    _(
                        "This meter reading source is created by its submitted Fleet document."
                    )
                )
            self.entry_mode = None
            expected_doctype = SOURCE_TYPE_DOCTYPES[self.source_type]
            if self.source_doctype != expected_doctype or not self.source_document:
                frappe.throw(_("The meter reading source document is incomplete."))
            self.event_order = self.name
        elif not manual_entry:
            frappe.throw(_("Select a valid meter reading entry type."))

        if self.source_type == "Manual Correction":
            if not self.correction_of:
                frappe.throw(_("Select the approved meter reading being corrected."))
            self.entry_reason = None
            from sotrama.tp.validation import validate_linked_document_read_permission

            validate_linked_document_read_permission(
                "Vehicle Meter Reading", self.correction_of
            )
            original = frappe.get_doc("Vehicle Meter Reading", self.correction_of)
            if (
                original.docstatus != 1
                or original.superseded_by
                or not self.vehicle
                or not self.meter_type
                or self.vehicle != original.vehicle
                or self.meter_type != original.meter_type
            ):
                frappe.throw(
                    _("Only an active reading for the same Vehicle and meter can be corrected.")
                )
            self.vehicle = original.vehicle
            self.company = original.company
            self.meter_type = original.meter_type
            if self.reading_datetime in (None, ""):
                self.reading_datetime = original.reading_datetime
            self.source_doctype = "Vehicle Meter Reading"
            self.source_document = original.name
            self.event_order = original.event_order or original.name
        elif self.source_type == "Manual Reading":
            self.correction_of = None
            self.correction_reason = None
            self.source_document = None
            self.source_doctype = None
            if not self.vehicle:
                frappe.throw(_("Select a Vehicle for this meter reading."))
            if self.reading_datetime in (None, ""):
                self.reading_datetime = now_datetime()
            self.event_order = self.name
        elif self.source_type in SOURCE_TYPE_DOCTYPES:
            # System-generated readings already received their source metadata above.
            # Do not route them through the manual-entry validation branch.
            pass
        else:
            frappe.throw(_("Select a valid meter reading source type."))

        if not self.vehicle:
            frappe.throw(_("Vehicle is required for a meter reading."))
        vehicle = frappe.get_doc("Fleet Vehicle", self.vehicle)
        if vehicle.docstatus != 1:
            frappe.throw(
                _("Meter readings can only be recorded for a submitted Vehicle.")
            )
        frappe.has_permission(
            "Fleet Vehicle",
            "read",
            doc=vehicle.name,
            throw=True,
            ignore_share_permissions=True,
        )
        if self.company and self.company != vehicle.company:
            frappe.throw(_("Meter reading Company must match its Vehicle Company."))
        self.company = vehicle.company

        from sotrama.tp.settings import validate_company_access

        validate_company_access(self.company, "Fleet Vehicle")

    def _validate_immutable_history(self):
        previous = self.get_doc_before_save()
        if not previous or previous.docstatus != 1:
            return
        fields = (
            "vehicle",
            "company",
            "meter_type",
            "reading",
            "reading_datetime",
            "source_type",
            "entry_mode",
            "source_doctype",
            "source_document",
            "correction_of",
            "correction_reason",
            "entry_reason",
            "source_key",
            "event_order",
            "recorded_by",
            "approved_by",
            "approved_on",
            "superseded_by",
        )
        if any(self.get(fieldname) != previous.get(fieldname) for fieldname in fields):
            frappe.throw(
                _(
                    "Submitted meter readings are immutable. Submit a correction instead."
                )
            )

    def _validate_system_fields(self):
        previous = self.get_doc_before_save()
        if not previous:
            if self.approved_by or self.approved_on or self.superseded_by:
                frappe.throw(
                    _(
                        "Approval and replacement fields are managed by the meter workflow."
                    )
                )
            self.recorded_by = frappe.session.user
            return
        if previous.docstatus == 0 and previous.recorded_by != self.recorded_by:
            frappe.throw(_("Recorded By is set automatically and cannot be changed."))
        if previous.docstatus == 0 and any(
            (self.approved_by, self.approved_on, self.superseded_by)
        ):
            frappe.throw(
                _("Approval and replacement fields are managed by the meter workflow.")
            )

    def _validate_reading(self):
        if self.meter_type not in METER_FIELDNAMES:
            frappe.throw(_("Select a valid meter type."))
        if self.reading in (None, "") or flt(self.reading) < 0:
            frappe.throw(_("Meter reading cannot be negative or empty."))
        if not self.reading_datetime:
            frappe.throw(_("Reading Date and Time is required."))
        if get_datetime(self.reading_datetime) > now_datetime():
            frappe.throw(_("A meter reading cannot be dated in the future."))

    def _validate_source(self):
        if (
            self.source_type in MANUAL_ENTRY_TYPES
            and frappe.session.user != "Administrator"
            and not (set(frappe.get_roles()) & MANUAL_READING_ROLES)
        ):
            frappe.throw(
                _(
                    "Only Fleet Managers and System Managers can enter or correct meter readings."
                ),
                frappe.PermissionError,
            )
        if self.source_type == "Manual Reading" and not self.entry_reason:
            frappe.throw(_("Enter the reason for this manual meter reading."))
        if self.source_type == "Manual Correction":
            if not self.correction_reason:
                frappe.throw(_("Enter the reason for correcting this meter reading."))
            if flt(self.reading) == flt(
                frappe.db.get_value(
                    "Vehicle Meter Reading", self.correction_of, "reading"
                )
            ):
                frappe.throw(
                    _("The correction must contain a different meter reading.")
                )

        if self.source_type in SOURCE_TYPE_DOCTYPES:
            if not frappe.db.exists(self.source_doctype, self.source_document):
                frappe.throw(_("The meter reading source document does not exist."))
            source_company = frappe.db.get_value(
                self.source_doctype, self.source_document, "company"
            )
            source_vehicle = (
                self.source_document
                if self.source_doctype == "Fleet Vehicle"
                else frappe.db.get_value(
                    self.source_doctype, self.source_document, "vehicle"
                )
            )
            if source_company != self.company or source_vehicle != self.vehicle:
                frappe.throw(
                    _(
                        "Meter reading source must belong to the selected Vehicle Company."
                    )
                )
        elif self.source_type == "Manual Correction" and (
            self.source_doctype != "Vehicle Meter Reading"
            or self.source_document != self.correction_of
        ):
            frappe.throw(
                _("The correction source must match the reading being corrected.")
            )

    def _set_source_key(self):
        if self.source_type in SOURCE_TYPE_DOCTYPES:
            self.source_key = _get_source_key(
                self.source_type, self.source_document, self.meter_type
            )
        elif self.source_type == "Manual Correction":
            self.source_key = _get_source_key(
                "Manual Correction", self.correction_of, self.meter_type
            )
        else:
            self.source_key = _get_source_key(
                "Manual Reading", self.name, self.meter_type
            )

    def _get_locked_readings(self):
        rows = frappe.db.get_values(
            "Vehicle Meter Reading",
            {
                "vehicle": self.vehicle,
                "meter_type": self.meter_type,
                "docstatus": 1,
            },
            ["name", "reading", "reading_datetime", "event_order", "superseded_by"],
            order_by="reading_datetime asc, event_order asc",
            as_dict=True,
            for_update=True,
        )
        return [row for row in rows if not row.superseded_by and row.name != self.name]

    def _validate_position(self, rows, *, exclude_name=None):
        rows = [row for row in rows if row.name != exclude_name]

        def sort_key(row):
            return _reading_event_sort_key(
                row.reading_datetime, row.event_order, row.name
            )

        candidate_key = _reading_event_sort_key(
            self.reading_datetime, self.event_order, self.name
        )
        previous = [row for row in rows if sort_key(row) < candidate_key]
        following = [row for row in rows if sort_key(row) >= candidate_key]
        if previous:
            latest_previous = max(previous, key=sort_key)
            if flt(self.reading) < flt(latest_previous.reading):
                frappe.throw(
                    _(
                        "Reading {0} cannot be lower than the previous reading {1}."
                    ).format(self.reading, latest_previous.reading)
                )
        if following:
            earliest_following = min(following, key=sort_key)
            if flt(self.reading) > flt(earliest_following.reading):
                frappe.throw(
                    _("Reading {0} cannot be higher than the next reading {1}.").format(
                        self.reading, earliest_following.reading
                    )
                )

    def _apply_submitted_reading(self):
        vehicle = frappe.get_doc("Fleet Vehicle", self.vehicle, for_update=True)
        if vehicle.docstatus != 1 or vehicle.company != self.company:
            frappe.throw(
                _("The submitted Vehicle and Company no longer match this reading.")
            )

        original = None
        if self.source_type == "Manual Correction":
            original = frappe.get_doc(
                "Vehicle Meter Reading", self.correction_of, for_update=True
            )
            if (
                original.docstatus != 1
                or original.superseded_by
                or original.vehicle != self.vehicle
                or original.meter_type != self.meter_type
            ):
                frappe.throw(
                    _(
                        "Only an active reading for the same Vehicle and meter can be corrected."
                    )
                )

        rows = self._get_locked_readings()
        self._validate_position(
            rows,
            exclude_name=original.name if original else None,
        )

        if original:
            frappe.db.set_value(
                "Vehicle Meter Reading",
                original.name,
                "superseded_by",
                self.name,
                update_modified=False,
            )

        active_rows = [
            row for row in rows if row.name != (original.name if original else None)
        ]
        active_rows.append(
            frappe._dict(
                name=self.name,
                reading=self.reading,
                reading_datetime=self.reading_datetime,
                event_order=self.event_order,
            )
        )
        latest = max(
            active_rows,
            key=lambda row: _reading_event_sort_key(
                row.reading_datetime, row.event_order, row.name
            ),
        )
        frappe.db.set_value(
            "Fleet Vehicle",
            self.vehicle,
            METER_FIELDNAMES[self.meter_type],
            latest.reading,
            update_modified=False,
        )
        self.approved_by = frappe.session.user
        self.approved_on = now_datetime()
        frappe.db.set_value(
            self.doctype,
            self.name,
            {"approved_by": self.approved_by, "approved_on": self.approved_on},
            update_modified=False,
        )
