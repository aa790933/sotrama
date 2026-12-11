import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_months, flt, today

FLEET_MAINTENANCE_PLAN_STATUS_TRANSITIONS = {
    "Active": {"Paused", "Completed"},
    "Paused": {"Active", "Completed"},
    "Completed": set(),
}


# Frappe declares `Float` as a NOT NULL column with `DEFAULT 0` (see
# `NOT_NULL_TYPES` and `get_not_null_defaults` in `frappe/database/schema.py`),
# and `get_valid_dict()` casts an untouched reading with `flt()`. An unrecorded
# reading would therefore read back as `0.0`, indistinguishable from a vehicle
# that genuinely sits at 0 km. The distinction is made where the value enters:
# `_normalize_meter_readings` stores a submitted blank as `None` instead of a
# cast zero, so `_was_meter_reading_cleared` can tell a deliberate zero (stored
# as the float `0.0`) from a value nobody entered (`None` or blank).
NOT_RECORDED_METER_READINGS = (None, "")


def _is_blank_meter_reading(value):
    """Return True for a value a form submits for a field the user left empty."""
    return value in NOT_RECORDED_METER_READINGS or (
        isinstance(value, str) and not value.strip()
    )


def _was_meter_reading_cleared(value):
    """Return True when `value` is not a reading anyone could have typed in.

    A deliberate zero survives this check: it reaches the guard as the int `0`
    or the stored float `0.0`, never as `None` or a blank string. Booleans are
    excluded because `True in (0, "")` is True.
    """
    if isinstance(value, bool):
        return False
    return _is_blank_meter_reading(value)


class FleetMaintenancePlan(Document):
    """
    Fleet Maintenance Plan — defines recurring preventive maintenance
    for a vehicle. Supports calendar, mileage, and operating-hour intervals.
    Auto-generates the next occurrence on completion.
    """

    def validate(self):
        self._set_company_from_vehicle()
        self._normalize_meter_readings()
        self._validate_job_type()
        self._validate_interval()
        self._validate_status_transition()
        self._validate_system_managed_fields()

    def before_save(self):
        self._normalize_meter_readings()

    def _normalize_meter_readings(self):
        """Store a submitted blank meter reading as "not recorded".

        A form sends a field the user left empty as `None` or `""`, and Frappe's
        `Float` cast would persist either as `0.0`. Keeping `None` in memory lets
        `validate()` and the completion guard below see that nobody entered a
        reading, while a real `0.0` is preserved untouched.
        """
        for fieldname in ("last_service_odometer", "last_service_engine_hours"):
            if _is_blank_meter_reading(self.get(fieldname)):
                self.set(fieldname, None)

    def _validate_job_type(self):
        if not self.job_type:
            return

        previous = self.get_doc_before_save()
        job_type_changed = (
            not previous
            or getattr(self, "_action", None) == "submit"
            or previous.job_type != self.job_type
        )
        if not job_type_changed or frappe.flags.get(
            "in_fleet_maintenance_plan_generation"
        ):
            return

        from sotrama.tp.validation import validate_linked_document_read_permission

        validate_linked_document_read_permission("Maintenance Job Type", self.job_type)
        if not frappe.db.get_value("Maintenance Job Type", self.job_type, "active"):
            frappe.throw(_("Select an active Maintenance Job Type."))

    def _validate_status_transition(self):
        previous = self.get_doc_before_save()
        if self.docstatus == 0 and self.status != "Active":
            frappe.throw(_("A new Fleet Maintenance Plan must start in Active status."))
        status_changed = not previous or previous.status != self.status
        if not status_changed:
            return
        if (
            previous
            and previous.docstatus == 1
            and self.status
            not in FLEET_MAINTENANCE_PLAN_STATUS_TRANSITIONS.get(previous.status, set())
        ):
            frappe.throw(
                _("Fleet Maintenance Plan cannot change from {0} to {1}.").format(
                    previous.status, self.status
                )
            )
        if (
            self.status == "Completed"
            and self.schedule_type == "Mileage"
            and _was_meter_reading_cleared(self.last_service_odometer)
        ):
            frappe.throw(
                _(
                    "Record the last service odometer before completing a mileage-based schedule."
                )
            )
        if (
            self.status == "Completed"
            and self.schedule_type == "Operating Hours"
            and _was_meter_reading_cleared(self.last_service_engine_hours)
        ):
            frappe.throw(
                _(
                    "Record the last service engine hours before completing an operating-hours schedule."
                )
            )

    def _validate_system_managed_fields(self):
        previous = self.get_doc_before_save()
        fields = (
            "next_schedule",
            "last_service_job_card",
            "last_service_engine_hours",
            "next_due_engine_hours",
        )
        if not previous:
            if any(
                self.get(fieldname)
                for fieldname in ("next_schedule", "last_service_job_card")
            ) and not frappe.flags.get("in_fleet_maintenance_plan_generation"):
                frappe.throw(
                    _(
                        "Next Schedule and Last Service Job Card are managed by the maintenance workflow."
                    )
                )
            return
        for fieldname in fields:
            current_value = self.get(fieldname)
            previous_value = previous.get(fieldname)
            if fieldname in {"last_service_engine_hours", "next_due_engine_hours"}:
                changed = flt(current_value) != flt(previous_value)
            else:
                changed = current_value != previous_value
            if changed:
                frappe.throw(
                    _("{0} is managed by the maintenance workflow.").format(
                        frappe.get_meta(self.doctype).get_label(fieldname)
                    )
                )

    def on_update_after_submit(self):
        previous = self.get_doc_before_save()
        if not previous or previous.status == self.status:
            return
        if self.status == "Completed":
            self._create_next_occurrence()
        self.add_comment(
            "Edit",
            _("Fleet Maintenance Plan status changed from {0} to {1}.").format(
                previous.status, self.status
            ),
        )

    def _set_company_from_vehicle(self):
        if not self.vehicle:
            return

        from sotrama.tp.validation import validate_submitted_vehicle

        vehicle = validate_submitted_vehicle(self.vehicle)
        vehicle_company = vehicle.company
        if vehicle_company:
            from sotrama.tp.settings import validate_company_access

            validate_company_access(vehicle_company, "Fleet Vehicle")
        if self.company and vehicle_company and self.company != vehicle_company:
            frappe.throw(
                _("Fleet Maintenance Plan Company must match the Vehicle Company.")
            )
        self.company = vehicle_company or self.company
        from sotrama.tp.settings import validate_company_access

        validate_company_access(self.company, "Fleet Maintenance Plan")

    def on_submit(self):
        self._create_next_occurrence()

    def on_cancel(self):
        """Release predecessor links when a generated successor is cancelled."""
        predecessors = frappe.get_all(
            "Fleet Maintenance Plan",
            filters={"next_schedule": self.name},
            pluck="name",
            limit=0,
        )
        for predecessor in predecessors:
            predecessor_doc = frappe.get_doc("Fleet Maintenance Plan", predecessor)
            if predecessor_doc.company != self.company:
                frappe.throw(
                    _("Cannot update a predecessor schedule from another Company."),
                    frappe.PermissionError,
                )
            from sotrama.tp.settings import validate_company_access

            validate_company_access(predecessor_doc.company, "Fleet Maintenance Plan")
            if not frappe.has_permission(
                "Fleet Maintenance Plan", "write", doc=predecessor_doc
            ):
                frappe.throw(
                    _("You do not have permission to update the predecessor Fleet Maintenance Plan."),
                    frappe.PermissionError,
                )
            frappe.db.set_value(
                "Fleet Maintenance Plan", predecessor, "next_schedule", None
            )
            predecessor_doc.add_comment(
                "Info",
                _("Generated successor Fleet Maintenance Plan {0} was cancelled.").format(
                    self.name
                ),
            )

    def before_cancel(self):
        """Do not orphan an active successor generated by this schedule."""
        if not self.next_schedule:
            return

        from sotrama.tp.validation import validate_linked_document_read_permission

        validate_linked_document_read_permission(
            "Fleet Maintenance Plan", self.next_schedule
        )
        successor_docstatus = frappe.db.get_value(
            "Fleet Maintenance Plan", self.next_schedule, "docstatus"
        )
        if successor_docstatus == 1:
            frappe.throw(
                _(
                    "Cancel the active successor Fleet Maintenance Plan before cancelling this completed schedule."
                )
            )

    def _validate_interval(self):
        self._validate_non_negative_meter_values()
        if not self.schedule_type:
            frappe.throw(_("Schedule Type is required"))
        if self.schedule_type == "Calendar" and (
            self.interval_months is None or self.interval_months <= 0
        ):
            frappe.throw(
                _("Interval Months must be greater than zero for a Calendar schedule.")
            )
        if self.schedule_type == "Mileage" and (
            self.interval_km is None or self.interval_km <= 0
        ):
            frappe.throw(
                _("Interval KM must be greater than zero for a Mileage schedule.")
            )
        if self.schedule_type == "Operating Hours" and (
            self.interval_hours is None or self.interval_hours <= 0
        ):
            frappe.throw(
                _(
                    "Interval Engine Hours must be greater than zero for an Operating Hours schedule."
                )
            )
        if self.schedule_type == "Operating Hours":
            if self.last_service_engine_hours is None:
                frappe.throw(
                    _(
                        "Enter the current engine-hour reading when creating an Operating Hours schedule."
                    )
                )
            if self.last_service_engine_hours < 0:
                frappe.throw(
                    _("{0} cannot be negative.").format(
                        frappe.get_meta(self.doctype).get_label(
                            "last_service_engine_hours"
                        )
                    )
                )
            expected_due = self.last_service_engine_hours + self.interval_hours
            if not self.next_due_engine_hours:
                self.next_due_engine_hours = expected_due
            elif self.next_due_engine_hours != expected_due:
                frappe.throw(
                    _(
                        "Next Due Engine Hours must equal Last Service Engine Hours plus Interval Engine Hours."
                    )
                )

    def _create_next_occurrence(self):
        """Generate the next Fleet Maintenance Plan based on interval."""
        if not self.vehicle or not self.job_type:
            return

        # Only auto-generate if this schedule was just completed
        if self.status != "Completed":
            return

        if self.next_schedule and frappe.db.exists(
            "Fleet Maintenance Plan", self.next_schedule
        ):
            return

        next_sched = frappe.new_doc("Fleet Maintenance Plan")
        next_sched.vehicle = self.vehicle
        next_sched.company = self.company
        next_sched.schedule_type = self.schedule_type
        next_sched.job_type = self.job_type
        next_sched.interval_months = self.interval_months
        next_sched.interval_km = self.interval_km
        next_sched.interval_hours = self.interval_hours
        next_sched.last_service_date = self.last_service_date
        next_sched.last_service_odometer = self.last_service_odometer
        next_sched.last_service_engine_hours = self.last_service_engine_hours
        next_sched.last_service_job_card = self.last_service_job_card

        if self.schedule_type == "Calendar" and self.interval_months:
            next_sched.next_due_date = add_months(
                self.last_service_date or today(), self.interval_months
            )
        elif (
            self.schedule_type == "Mileage"
            and self.interval_km
            and self.last_service_odometer is not None
        ):
            next_sched.next_due_odometer = self.last_service_odometer + self.interval_km
        elif (
            self.schedule_type == "Operating Hours"
            and self.interval_hours
            and self.last_service_engine_hours is not None
        ):
            next_sched.next_due_engine_hours = (
                self.last_service_engine_hours + self.interval_hours
            )

        next_sched.status = "Active"
        previous_generation_flag = frappe.flags.get(
            "in_fleet_maintenance_plan_generation"
        )
        frappe.flags.in_fleet_maintenance_plan_generation = True
        try:
            next_sched.insert(ignore_permissions=True)
            next_sched.submit()
        finally:
            frappe.flags.in_fleet_maintenance_plan_generation = previous_generation_flag
        self.db_set("next_schedule", next_sched.name)

    def _validate_non_negative_meter_values(self):
        fields = (
            "last_service_odometer",
            "next_due_odometer",
            "last_service_engine_hours",
            "next_due_engine_hours",
        )
        for fieldname in fields:
            value = self.get(fieldname)
            if not _is_blank_meter_reading(value) and flt(value) < 0:
                frappe.throw(
                    _("{0} cannot be negative.").format(
                        frappe.get_meta(self.doctype).get_label(fieldname)
                    )
                )


@frappe.whitelist(methods=["POST"])
def update_fleet_maintenance_plan_status(name, status):
    """Apply a permission-checked operational transition to a submitted plan."""
    schedule = frappe.get_doc("Fleet Maintenance Plan", name)
    schedule.check_permission("write")
    schedule = frappe.get_doc("Fleet Maintenance Plan", name, for_update=True)
    schedule.check_permission("write")
    schedule._validate_non_negative_meter_values()
    if schedule.docstatus != 1:
        frappe.throw(
            _("Only submitted Fleet Maintenance Plans can change operational status.")
        )
    if schedule.status == status:
        return {"status": status, "next_schedule": schedule.next_schedule}
    if status not in FLEET_MAINTENANCE_PLAN_STATUS_TRANSITIONS.get(
        schedule.status, set()
    ):
        frappe.throw(
            _("Fleet Maintenance Plan cannot change from {0} to {1}.").format(
                schedule.status, status
            )
        )

    previous_status = schedule.status
    if (
        status == "Completed"
        and schedule.schedule_type == "Mileage"
        and _was_meter_reading_cleared(schedule.last_service_odometer)
    ):
        frappe.throw(
            _(
                "Record the last service odometer before completing a mileage-based schedule."
            )
        )
    if (
        status == "Completed"
        and schedule.schedule_type == "Operating Hours"
        and _was_meter_reading_cleared(schedule.last_service_engine_hours)
    ):
        frappe.throw(
            _(
                "Record the last service engine hours before completing an operating-hours schedule."
            )
        )

    schedule.db_set("status", status)
    schedule.reload()
    if status == "Completed":
        schedule._create_next_occurrence()
    schedule.add_comment(
        "Edit",
        _("Fleet Maintenance Plan status changed from {0} to {1}.").format(
            previous_status, status
        ),
    )
    return {"status": status, "next_schedule": schedule.next_schedule}
