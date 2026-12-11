import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_datetime, getdate, now_datetime, today

from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
    _is_blank_meter_reading,
)


class MaintenanceJobCard(Document):
    """
    Maintenance Job Card — the core work order for every repair,
    service, or maintenance event on a fleet vehicle.
    Tracks parts, labour, vendor, costs, and links to breakdowns.
    """

    def validate(self):
        self._validate_dates()
        self._set_company_and_cost_center()
        from sotrama.tp.settings import validate_company_access

        validate_company_access(self.company, "Maintenance Job Card")
        self._validate_breakdown_links()
        self._validate_odometer()
        self._validate_engine_hours()
        self._validate_driver_at_time()
        self._validate_labour_lines()
        self._validate_other_costs()
        # Capture new closing readings before the tamper guard, then let the guard
        # protect the stored flags. `_generate_next_schedule` needs them because
        # the Float column cannot represent "not entered" once it is 0.0.
        self._capture_meter_reading_presence()
        self._validate_system_managed_fields()
        self._revalidate_completion_signoffs()
        self._calculate_totals()
        self._validate_maintenance_schedule()
        self._validate_job_type()

    def _validate_job_type(self):
        if not self.job_type:
            return

        previous = self.get_doc_before_save()
        job_type_changed = (
            not previous
            or getattr(self, "_action", None) == "submit"
            or previous.job_type != self.job_type
        )
        if not job_type_changed:
            return

        from sotrama.tp.validation import validate_linked_document_read_permission

        validate_linked_document_read_permission("Maintenance Job Type", self.job_type)
        if frappe.db.get_value("Maintenance Job Type", self.job_type, "active"):
            return

        if self.maintenance_schedule:
            schedule = frappe.db.get_value(
                "Fleet Maintenance Plan",
                self.maintenance_schedule,
                ["job_type", "status", "docstatus"],
                as_dict=True,
            )
            if (
                schedule
                and schedule.job_type == self.job_type
                and schedule.status == "Active"
                and schedule.docstatus == 1
            ):
                return

        frappe.throw(_("Select an active Maintenance Job Type."))

    def on_submit(self):
        self._post_stock_entries()
        self._record_vehicle_meter_readings()
        self._generate_next_schedule()

    def on_cancel(self):
        self._cancel_stock_entry()
        self._restore_schedule_on_cancel()

    def before_submit(self):
        if self.status != "Completed":
            frappe.throw(
                _("Set the Maintenance Job Card status to Completed before submitting.")
            )
        if not self.technician_signoff_by or not self.technician_signoff_at:
            frappe.throw(_("Technician sign-off is required before submitting the Job Card."))
        if self.functional_test_result not in {"Satisfactory", "Not Applicable"}:
            frappe.throw(
                _("Functional Test Result must be Satisfactory or Not Applicable before submission.")
            )
        self._validate_functional_test_result()
        if (
            self.return_to_service_status != "Approved"
            or not self.return_to_service_approved_by
            or not self.return_to_service_approved_at
        ):
            frappe.throw(
                _("A Fleet Manager must approve Return to Service before the Job Card is submitted.")
            )
        self._validated_part_rows()

    def _validate_functional_test_result(self):
        if self.functional_test_result == "Not Applicable" and not (
            self.functional_test_notes or ""
        ).strip():
            frappe.throw(
                _("Explain why the functional test is not applicable before Return to Service approval.")
            )

    def _validate_system_managed_fields(self):
        fields = (
            "stock_entry",
            "total_parts_cost",
            "linked_maintenance_schedule",
            "previous_schedule_last_service_date",
            "previous_schedule_last_service_odometer",
            "previous_schedule_last_service_job_card",
            "previous_schedule_next_due_date",
            "previous_schedule_next_due_odometer",
            "applied_schedule_last_service_odometer",
            "previous_schedule_last_service_engine_hours",
            "previous_schedule_next_due_engine_hours",
            "applied_schedule_last_service_engine_hours",
            "linked_breakdown",
            "linked_breakdown_incident",
            "technician_signoff_by",
            "technician_signoff_at",
            "return_to_service_approved_by",
            "return_to_service_approved_at",
        )
        approval_fields = {"return_to_service_approved_by", "return_to_service_approved_at"}
        previous = self.get_doc_before_save()
        if not previous:
            if (
                self.return_to_service_status not in (None, "Pending")
                or any(self.get(fieldname) for fieldname in fields)
            ):
                allowed_breakdown_link = (
                    frappe.flags.get("in_breakdown_job_card_creation")
                    and self.linked_breakdown_incident
                    and not self.linked_breakdown
                    and not any(
                        self.get(fieldname)
                        for fieldname in fields
                        if fieldname != "linked_breakdown_incident"
                    )
                )
                if allowed_breakdown_link:
                    return
                frappe.throw(
                    _(
                        "Stock Entry and schedule history fields are managed by the maintenance workflow."
                    )
                )
            return
        for fieldname in fields:
            if fieldname in approval_fields and (
                frappe.flags.get("in_return_to_service_approval_for") == self.name
            ):
                continue
            current_value = self.get(fieldname)
            previous_value = previous.get(fieldname)
            if fieldname in {
                "total_parts_cost",
                "previous_schedule_last_service_odometer",
                "previous_schedule_next_due_odometer",
                "applied_schedule_last_service_odometer",
                "previous_schedule_last_service_engine_hours",
                "previous_schedule_next_due_engine_hours",
                "applied_schedule_last_service_engine_hours",
            }:
                # Frappe's Float fields can materialize an unset database NULL
                # as 0 on a fresh document. Treat only that empty-value pair as
                # equivalent; non-zero workflow history remains protected.
                changed = flt(current_value) != flt(previous_value)
            else:
                changed = current_value != previous_value
            if changed:
                frappe.throw(
                    _("{0} is managed by the maintenance workflow.").format(
                        frappe.get_meta(self.doctype).get_label(fieldname)
                    )
                )
        if (
            previous.return_to_service_status != self.return_to_service_status
            and frappe.flags.get("in_return_to_service_approval_for") != self.name
        ):
            frappe.throw(_("Return to Service Status is managed by the maintenance workflow."))

    @staticmethod
    def _normalize_signoff_child_rows(rows):
        metadata_fields = {
            "name",
            "parent",
            "parenttype",
            "parentfield",
            "parentname",
            "idx",
            "creation",
            "modified",
            "modified_by",
            "owner",
            "docstatus",
        }
        return [
            {
                key: value
                for key, value in (
                    row.as_dict() if hasattr(row, "as_dict") else dict(row)
                ).items()
                if key not in metadata_fields
            }
            for row in rows or []
        ]

    def _revalidate_completion_signoffs(self):
        previous = self.get_doc_before_save()
        if self.docstatus != 0:
            return

        if self.status == "Completed" and (not previous or previous.status != "Completed"):
            self.technician_signoff_by = frappe.session.user
            self.technician_signoff_at = now_datetime()
            return

        if not previous or previous.status != "Completed":
            return

        tracked_fields = (
            "status",
            "job_date",
            "completion_date",
            "vehicle",
            "job_nature",
            "job_type",
            "maintenance_schedule",
            "supplier",
            "driver_at_time",
            "project",
            "cost_center",
            "reported_issue",
            "diagnosis",
            "work_performed",
            "odometer_before",
            "odometer_after",
            "engine_hours_before",
            "engine_hours_after",
            "work_start_time",
            "work_end_time",
            "functional_test_result",
            "functional_test_notes",
            "return_to_service_notes",
            "parts_used",
            "labour_lines",
            "other_costs",
            "photos",
            "notes",
        )
        child_table_fields = {"parts_used", "labour_lines", "other_costs", "photos"}
        work_changed = False
        for fieldname in tracked_fields:
            current_value = self.get(fieldname)
            previous_value = previous.get(fieldname)
            if fieldname in child_table_fields:
                current_value = self._normalize_signoff_child_rows(current_value)
                previous_value = self._normalize_signoff_child_rows(previous_value)
            if current_value != previous_value:
                work_changed = True
                break
        if not work_changed:
            return

        self.status = "In Progress"
        self.technician_signoff_by = None
        self.technician_signoff_at = None
        self.return_to_service_status = "Pending"
        self.return_to_service_approved_by = None
        self.return_to_service_approved_at = None

    def _validate_breakdown_links(self):
        """Keep any breakdown reference within this Job Card's Vehicle and Company."""
        for fieldname in ("linked_breakdown", "linked_breakdown_incident"):
            incident_name = self.get(fieldname)
            if not incident_name:
                continue
            from sotrama.tp.validation import validate_linked_document_read_permission

            validate_linked_document_read_permission(
                "Breakdown Incident", incident_name
            )
            incident = frappe.db.get_value(
                "Breakdown Incident",
                incident_name,
                ["company", "vehicle", "docstatus"],
                as_dict=True,
            )
            if not incident:
                frappe.throw(
                    _("Linked Breakdown Incident {0} does not exist.").format(
                        incident_name
                    )
                )
            if incident.company:
                from sotrama.tp.settings import validate_company_access

                validate_company_access(incident.company, "Breakdown Incident")
            if incident.company != self.company or incident.vehicle != self.vehicle:
                frappe.throw(
                    _(
                        "Linked Breakdown Incident must belong to the same Company and Vehicle as this Job Card."
                    )
                )
            if incident.docstatus != 1:
                frappe.throw(_("Linked Breakdown Incident must be submitted."))

    # ------------------------------------------------------------------

    def _validate_dates(self):
        if (
            self.job_date
            and self.completion_date
            and getdate(self.completion_date) < getdate(self.job_date)
        ):
            frappe.throw(_("Completion Date cannot be before Job Date"))

    def _set_company_and_cost_center(self):
        from sotrama.tp.settings import get_tp_company_setting, get_tp_setting

        if self.vehicle:
            from sotrama.tp.validation import validate_submitted_vehicle

            vehicle = validate_submitted_vehicle(
                self.vehicle, fields=("cost_center",)
            )
        else:
            vehicle = None
        vehicle_company = vehicle.company if vehicle else None
        if vehicle_company:
            from sotrama.tp.settings import validate_company_access

            validate_company_access(vehicle_company, "Fleet Vehicle")
        if self.company and vehicle_company and self.company != vehicle_company:
            frappe.throw(
                _("Maintenance Job Card Company must match its Vehicle Company.")
            )
        self.company = (
            vehicle_company or self.company or get_tp_setting("default_company")
        )
        if self.company:
            self.currency = frappe.db.get_value(
                "Company", self.company, "default_currency"
            )
            if not self.currency:
                frappe.throw(
                    _("The Maintenance Job Card Company must have a default currency.")
                )
        self.cost_center = (
            self.cost_center
            or (vehicle.cost_center if vehicle else None)
            or get_tp_company_setting(
                self.company, "default_cost_center", "Maintenance Job Card"
            )
        )

        if self.company and self.cost_center:
            from sotrama.tp.validation import validate_linked_document_read_permission

            validate_linked_document_read_permission("Cost Center", self.cost_center)
            cost_center_company = frappe.db.get_value(
                "Cost Center", self.cost_center, "company"
            )
            if cost_center_company:
                from sotrama.tp.settings import validate_company_access

                validate_company_access(cost_center_company, "Cost Center")
            if cost_center_company and cost_center_company != self.company:
                frappe.throw(
                    _("Cost Center {0} does not belong to Company {1}.").format(
                        self.cost_center, self.company
                    )
                )

    def _validate_maintenance_schedule(self):
        if (
            self.job_nature != "Scheduled Service"
            or not self.vehicle
            or not self.job_type
        ):
            self.maintenance_schedule = None
            return

        schedule_filters = {
            "vehicle": self.vehicle,
            "company": self.company,
            "job_type": self.job_type,
            "status": "Active",
            "docstatus": 1,
        }
        if self.maintenance_schedule:
            from sotrama.tp.validation import validate_linked_document_read_permission

            validate_linked_document_read_permission(
                "Fleet Maintenance Plan", self.maintenance_schedule
            )
            schedule = frappe.db.get_value(
                "Fleet Maintenance Plan",
                self.maintenance_schedule,
                [
                    "vehicle",
                    "job_type",
                    "schedule_type",
                    "status",
                    "docstatus",
                    "company",
                ],
                as_dict=True,
            )
            if not schedule:
                frappe.throw(
                    _(
                        "Select an active Fleet Maintenance Plan matching this Vehicle and Job Type."
                    )
                )
            if schedule.company:
                from sotrama.tp.settings import validate_company_access

                validate_company_access(schedule.company, "Fleet Maintenance Plan")
            if any(
                (
                    schedule.vehicle != self.vehicle,
                    schedule.company != self.company,
                    schedule.job_type != self.job_type,
                    schedule.status != "Active",
                    schedule.docstatus != 1,
                )
            ):
                frappe.throw(
                    _(
                        "Select an active Fleet Maintenance Plan matching this Vehicle and Job Type."
                    )
                )
            if (
                schedule.schedule_type == "Operating Hours"
                and self.engine_hours_after is None
            ):
                frappe.throw(
                    _(
                        "Engine Hours After is required for an Operating Hours maintenance schedule."
                    )
                )
            return

        schedules = frappe.get_list(
            "Fleet Maintenance Plan",
            filters=schedule_filters,
            fields=["name", "company"],
            order_by="creation desc",
            limit=2,
        )
        if len(schedules) > 1:
            frappe.throw(
                _(
                    "More than one active schedule exists for this Vehicle and Job Type. Select the schedule to complete."
                )
            )
        if schedules:
            from sotrama.tp.validation import validate_linked_document_read_permission

            schedule = schedules[0]
            validate_linked_document_read_permission(
                "Fleet Maintenance Plan", schedule.name
            )
            if schedule.company:
                from sotrama.tp.settings import validate_company_access

                validate_company_access(schedule.company, "Fleet Maintenance Plan")
            if schedule.company != self.company:
                frappe.throw(
                    _("The Fleet Maintenance Plan must belong to the Job Card Company.")
                )
            self.maintenance_schedule = schedule.name

    def _capture_meter_reading_presence(self):
        """Remember which closing meter readings were actually entered.

        Frappe stores every Float as `NOT NULL DEFAULT 0` and serializes an
        untouched value with `flt()`, so a blank reading and a real 0 km are
        stored identically. That distinction only exists while the submitted
        document is still in memory: once the card is reloaded from the database,
        `odometer_after` already reads 0.0. Capture it here so
        `_generate_next_schedule` can tell the two apart later.

        Only a brand-new card is captured. Recomputing on later saves would read
        the stored 0.0 as a real reading and erase the fact that nothing was
        entered.
        """
        if not self.is_new():
            return
        for fieldname in ("odometer_after_recorded", "engine_hours_after_recorded"):
            reading = self.get(fieldname.replace("_recorded", ""))
            self.set(fieldname, 0 if _is_blank_meter_reading(reading) else 1)

    def _validate_odometer(self):
        for fieldname in ("odometer_before", "odometer_after"):
            value = self.get(fieldname)
            if value not in (None, "") and flt(value) < 0:
                frappe.throw(
                    _("{0} cannot be negative.").format(
                        frappe.get_meta(self.doctype).get_label(fieldname)
                    )
                )
        if (
            self.odometer_before not in (None, "")
            and self.odometer_after not in (None, "")
            and flt(self.odometer_after) < flt(self.odometer_before)
        ):
            frappe.throw(
                _(
                    "Odometer After ({0}) cannot be less than Odometer Before ({1})"
                ).format(self.odometer_after, self.odometer_before)
            )

    def _validate_engine_hours(self):
        for fieldname in ("engine_hours_before", "engine_hours_after"):
            value = self.get(fieldname)
            if value not in (None, "") and flt(value) < 0:
                frappe.throw(
                    _("{0} cannot be negative.").format(
                        frappe.get_meta(self.doctype).get_label(fieldname)
                    )
                )
        if (
            self.engine_hours_before not in (None, "")
            and self.engine_hours_after not in (None, "")
            and flt(self.engine_hours_after) < flt(self.engine_hours_before)
        ):
            frappe.throw(
                _(
                    "Engine Hours After ({0}) cannot be less than Engine Hours Before ({1})."
                ).format(self.engine_hours_after, self.engine_hours_before)
            )

    def _validate_labour_lines(self):
        """Keep workshop labour linked to Employees in the work order's Company."""
        for row in self.labour_lines or []:
            if row.hours is not None and row.hours <= 0:
                frappe.throw(
                    _("Labour hours must be greater than zero on row {0}.").format(
                        row.idx
                    )
                )
            if row.rate is not None and row.rate < 0:
                frappe.throw(
                    _("Labour rate cannot be negative on row {0}.").format(row.idx)
                )
            if not row.mechanic:
                row.mechanic_name = None
                continue
            _validate_workshop_employee_lookup_access(
                self.company, "Maintenance Job Card"
            )

            employee = frappe.db.get_value(
                "Employee",
                {"name": row.mechanic, "company": self.company},
                ["company", "employee_name"],
                as_dict=True,
            )
            if not employee:
                frappe.throw(
                    _(
                        "Employee {0} on labour row {1} does not exist in the Job Card Company."
                    ).format(row.mechanic, row.idx)
                )
            if employee.company != self.company:
                frappe.throw(
                    _("The selected Employee is not part of the Job Card Company.")
                )
            row.mechanic_name = employee.employee_name

    def _validate_other_costs(self):
        """Other Costs are expenses, so negative values must not reduce totals."""
        for row in self.other_costs or []:
            if row.amount is not None and row.amount < 0:
                frappe.throw(
                    _("Other cost amount cannot be negative on row {0}.").format(
                        row.idx
                    )
                )

    def _validate_driver_at_time(self):
        """Keep historical driver attribution within the Job Card Company."""
        if not self.driver_at_time:
            return
        from sotrama.tp.validation import validate_linked_document_read_permission

        validate_linked_document_read_permission("Fleet Driver", self.driver_at_time)
        driver = frappe.db.get_value(
            "Fleet Driver", self.driver_at_time, ["company"], as_dict=True
        )
        if not driver:
            frappe.throw(_("The Driver at Time of Issue does not exist."))
        if driver.company:
            from sotrama.tp.settings import validate_company_access

            validate_company_access(driver.company, "Fleet Driver")
        if self.company and driver.company and driver.company != self.company:
            frappe.throw(
                _("Driver at Time of Issue must belong to the Job Card Company.")
            )

    def _calculate_totals(self):
        estimated_parts = 0
        for row in self.parts_used or []:
            row.amount = (row.quantity or 0) * (row.rate or 0)
            estimated_parts += row.amount

        total_labour = 0
        for row in self.labour_lines or []:
            row.amount = (row.hours or 0) * (row.rate or 0)
            total_labour += row.amount

        total_other = 0
        for row in self.other_costs or []:
            total_other += row.amount or 0

        actual_parts = flt(self.total_parts_cost) if self.docstatus == 1 else 0
        self.estimated_parts_cost = estimated_parts
        self.total_parts_cost = actual_parts
        self.total_labour_cost = total_labour
        self.total_other_cost = total_other
        self.estimated_total_cost = estimated_parts + total_labour + total_other
        self.total_cost = actual_parts + total_labour + total_other

    def _validated_part_rows(self):
        """Validate every Parts Used row once, for both submit-time checks."""
        from sotrama.tp.validation import validate_linked_document_read_permission

        rows = []
        for row in self.parts_used or []:
            if not row.item:
                frappe.throw(
                    _("Select a valid Item for maintenance part row {0}.").format(
                        row.idx
                    )
                )
            validate_linked_document_read_permission("Item", row.item)
            item = frappe.db.get_value(
                "Item", row.item, ["is_stock_item", "disabled"], as_dict=True
            )
            if not item:
                frappe.throw(
                    _("Select a valid Item for maintenance part row {0}.").format(
                        row.idx
                    )
                )
            if item.disabled:
                frappe.throw(
                    _("Disabled Item {0} cannot be used as a maintenance part.").format(
                        row.item
                    )
                )
            if not item.is_stock_item:
                frappe.throw(_("Item {0} is not a stock item.").format(row.item))
            if not row.quantity or row.quantity <= 0:
                frappe.throw(_("Part quantity must be greater than zero."))

            if row.rate is not None and row.rate < 0:
                frappe.throw(_("Part rate cannot be negative."))
            rows.append(row)
        return rows

    def _post_stock_entries(self):
        """
        Auto-post consumed parts as a Stock Entry on submit.
        Stock is issued only from an explicitly configured warehouse belonging
        to the vehicle's company. ERPNext resolves item valuation and accounts.
        """
        if not self.parts_used:
            return

        vehicle = frappe.get_doc("Fleet Vehicle", self.vehicle)
        company = self.company or vehicle.company
        if not company:
            frappe.throw(
                _(
                    "Set a Company on Vehicle {0} or in TP Settings before issuing stock."
                ).format(vehicle.name)
            )
        from sotrama.tp.settings import get_tp_company_setting
        from sotrama.tp.validation import validate_linked_document_read_permission

        warehouse = vehicle.parts_warehouse or get_tp_company_setting(
            company, "default_parts_warehouse", "Maintenance Job Card"
        )
        if not warehouse:
            frappe.throw(
                _(
                    "Set a Parts Warehouse on Vehicle {0} or in TP Settings before issuing stock."
                ).format(vehicle.name)
            )

        validate_linked_document_read_permission("Warehouse", warehouse)

        warehouse_company = frappe.db.get_value(
            "Warehouse", warehouse, ["company", "is_group", "disabled"], as_dict=True
        )
        if not warehouse_company or warehouse_company.company != company:
            frappe.throw(
                _("Warehouse {0} does not belong to company {1}.").format(
                    warehouse, company
                )
            )
        from sotrama.tp.settings import validate_company_access

        validate_company_access(warehouse_company.company, "Warehouse")
        if warehouse_company.is_group or warehouse_company.disabled:
            frappe.throw(_("Parts Warehouse must be an enabled leaf Warehouse."))

        stock_entry = frappe.new_doc("Stock Entry")
        stock_entry.stock_entry_type = "Material Issue"
        stock_entry.company = company
        stock_entry.set_posting_time = 1
        stock_entry.posting_date = self.job_date or frappe.utils.today()

        for row in self._validated_part_rows():
            stock_entry.append(
                "items",
                {
                    "item_code": row.item,
                    "qty": row.quantity,
                    "s_warehouse": warehouse,
                    "cost_center": self.cost_center,
                },
            )

        stock_entry.insert(ignore_permissions=True)
        stock_entry.submit()
        self._apply_stock_entry_valuation(stock_entry)

    def _apply_stock_entry_valuation(self, stock_entry):
        """Use ERPNext's posted outgoing stock valuation as the actual parts cost."""
        if stock_entry.docstatus != 1 or stock_entry.company != self.company:
            frappe.throw(
                _("The submitted Stock Entry must belong to the Job Card Company.")
            )

        self.stock_entry = stock_entry.name
        self.total_parts_cost = flt(stock_entry.total_outgoing_value)
        self.total_cost = (
            self.total_parts_cost
            + flt(self.total_labour_cost)
            + flt(self.total_other_cost)
        )
        self.db_set(
            {
                "stock_entry": self.stock_entry,
                "total_parts_cost": self.total_parts_cost,
                "total_cost": self.total_cost,
            }
        )

    def _cancel_stock_entry(self):
        """Cancel the linked stock issue together with its maintenance job card."""
        if not self.stock_entry or not frappe.db.exists(
            "Stock Entry", self.stock_entry
        ):
            return

        stock_entry = frappe.get_doc("Stock Entry", self.stock_entry)
        if stock_entry.docstatus == 1:
            stock_entry.cancel()

    def _record_vehicle_meter_readings(self):
        """Append final workshop readings to the immutable vehicle meter history."""
        if not self.vehicle:
            return
        from sotrama.tp.doctype.vehicle_meter_reading.vehicle_meter_reading import (
            record_vehicle_meter_reading,
        )

        reading_date = self.completion_date or self.job_date
        if self.work_end_time:
            reading_datetime = get_datetime(f"{reading_date} {self.work_end_time}")
        elif getdate(reading_date) == getdate(today()):
            reading_datetime = now_datetime()
        else:
            reading_datetime = get_datetime(f"{reading_date} 23:59:59")
        for meter_type, fieldname in (
            ("Odometer", "odometer_after"),
            ("Engine Hours", "engine_hours_after"),
        ):
            value = self.get(fieldname)
            if value is None:
                continue
            record_vehicle_meter_reading(
                vehicle=self.vehicle,
                company=self.company,
                meter_type=meter_type,
                reading=value,
                reading_datetime=reading_datetime,
                source_type="Maintenance Job Card",
                source_doctype=self.doctype,
                source_document=self.name,
            )

    def _generate_next_schedule(self):
        """
        If this job is a scheduled service, create the next Fleet Maintenance Plan
        occurrence based on the job type interval.
        """
        if (
            self.job_nature != "Scheduled Service"
            or not self.job_type
            or not self.vehicle
        ):
            return

        if self.maintenance_schedule:
            sched = frappe.get_doc("Fleet Maintenance Plan", self.maintenance_schedule)
            self.linked_maintenance_schedule = sched.name
            self.previous_schedule_last_service_date = sched.last_service_date
            self.previous_schedule_last_service_odometer = sched.last_service_odometer
            self.previous_schedule_last_service_engine_hours = (
                sched.last_service_engine_hours
            )
            self.previous_schedule_last_service_job_card = sched.last_service_job_card
            self.previous_schedule_next_due_date = sched.next_due_date
            self.previous_schedule_next_due_odometer = sched.next_due_odometer
            self.previous_schedule_next_due_engine_hours = (
                sched.next_due_engine_hours
            )
            # Frappe stores every Float as NOT NULL DEFAULT 0, so a card that
            # recorded no closing reading and one that recorded a real 0 km both
            # read back as 0.0. The `*_recorded` flags are the only honest signal:
            # without them, keep the plan's own last reading instead of writing the
            # column default over a real service reading.
            service_odometer = (
                self.odometer_after
                if self.odometer_after_recorded
                else sched.last_service_odometer
            )
            self.applied_schedule_last_service_odometer = service_odometer
            service_engine_hours = (
                self.engine_hours_after
                if self.engine_hours_after_recorded
                else sched.last_service_engine_hours
            )
            self.applied_schedule_last_service_engine_hours = service_engine_hours
            self.db_set(
                {
                    "linked_maintenance_schedule": self.linked_maintenance_schedule,
                    "odometer_after_recorded": self.odometer_after_recorded,
                    "engine_hours_after_recorded": self.engine_hours_after_recorded,
                    "previous_schedule_last_service_date": self.previous_schedule_last_service_date,
                    "previous_schedule_last_service_odometer": self.previous_schedule_last_service_odometer,
                    "previous_schedule_last_service_job_card": self.previous_schedule_last_service_job_card,
                    "previous_schedule_next_due_date": self.previous_schedule_next_due_date,
                    "previous_schedule_next_due_odometer": self.previous_schedule_next_due_odometer,
                    "applied_schedule_last_service_odometer": self.applied_schedule_last_service_odometer,
                    "previous_schedule_last_service_engine_hours": self.previous_schedule_last_service_engine_hours,
                    "previous_schedule_next_due_engine_hours": self.previous_schedule_next_due_engine_hours,
                    "applied_schedule_last_service_engine_hours": self.applied_schedule_last_service_engine_hours,
                }
            )
            sched.last_service_date = self.job_date
            sched.last_service_odometer = service_odometer
            sched.last_service_engine_hours = service_engine_hours
            sched.last_service_job_card = self.name

            # Calculate next due based on mileage interval
            if (
                sched.schedule_type == "Mileage"
                and sched.interval_km
                and service_odometer is not None
            ):
                sched.next_due_odometer = service_odometer + sched.interval_km
            elif sched.schedule_type == "Calendar" and sched.interval_months:
                from frappe.utils import add_months

                sched.next_due_date = add_months(
                    self.job_date or frappe.utils.today(), sched.interval_months
                )
            elif (
                sched.schedule_type == "Operating Hours"
                and sched.interval_hours
                and service_engine_hours is not None
            ):
                sched.next_due_engine_hours = (
                    service_engine_hours + sched.interval_hours
                )

            frappe.db.set_value(
                "Fleet Maintenance Plan",
                sched.name,
                {
                    "last_service_date": self.job_date,
                    "last_service_odometer": service_odometer,
                    "last_service_job_card": self.name,
                    "next_due_odometer": sched.next_due_odometer,
                    "last_service_engine_hours": service_engine_hours,
                    "next_due_engine_hours": sched.next_due_engine_hours,
                    "next_due_date": sched.next_due_date,
                },
            )

    def _restore_schedule_on_cancel(self):
        if not self.linked_maintenance_schedule or not frappe.db.exists(
            "Fleet Maintenance Plan", self.linked_maintenance_schedule
        ):
            return

        schedule = frappe.get_doc(
            "Fleet Maintenance Plan", self.linked_maintenance_schedule
        )
        # Do not overwrite a newer service's schedule update.
        if schedule.last_service_job_card == self.name:
            schedule.db_set(
                {
                    "last_service_date": self.previous_schedule_last_service_date,
                    "last_service_odometer": self.previous_schedule_last_service_odometer,
                    "last_service_job_card": self.previous_schedule_last_service_job_card,
                    "next_due_date": self.previous_schedule_next_due_date,
                    "next_due_odometer": self.previous_schedule_next_due_odometer,
                    "last_service_engine_hours": self.previous_schedule_last_service_engine_hours,
                    "next_due_engine_hours": self.previous_schedule_next_due_engine_hours,
                }
            )


def _validate_workshop_employee_lookup_access(company, target_doctype):
    """Allow a limited Employee projection only for an authorized Fleet workflow."""
    frappe.only_for(["System Manager", "Fleet Manager", "Workshop"])
    if not isinstance(company, str) or not company.strip():
        frappe.throw(_("A valid Company is required to search workshop Employees."))

    company = company.strip()
    if target_doctype not in {
        "Maintenance Job Card",
        "Vehicle Inspection",
        "Operational Task",
    }:
        frappe.throw(
            _("Employee lookup is not available for this DocType."),
            frappe.PermissionError,
        )
    if not (
        frappe.has_permission(target_doctype, "write")
        or frappe.has_permission(target_doctype, "create")
    ):
        frappe.throw(
            _("You do not have permission to look up Employees for this Fleet record."),
            frappe.PermissionError,
        )

    from sotrama.tp.settings import validate_company_access

    validate_company_access(company, target_doctype)
    validate_company_access(company, "Employee")
    validate_company_access(company, "Fleet Vehicle")


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_workshop_employees(
    doctype, txt, searchfield, start, page_len, filters, **kwargs
):
    """Search only active employee names for the current accessible fleet Company.

    This deliberately avoids granting Fleet Manager or Workshop broad read
    access to HRMS Employee records and their personal information.
    """
    if doctype != "Employee":
        frappe.throw(_("This search is only for Frappe HR Employee records."))

    filters = frappe.parse_json(filters) if isinstance(filters, str) else filters
    if filters is None:
        filters = {}
    if not isinstance(filters, dict):
        frappe.throw(_("Invalid Employee search filters."))
    company = filters.get("company")
    target_doctype = filters.get("target_doctype")
    if not company:
        return []

    _validate_workshop_employee_lookup_access(company, target_doctype)
    company = company.strip()
    search_text = f"%{txt or ''}%"
    return frappe.get_all(
        "Employee",
        filters={"company": company, "status": "Active"},
        or_filters=[
            ["Employee", "name", "like", search_text],
            ["Employee", "employee_name", "like", search_text],
        ],
        fields=["name", "employee_name", "designation"],
        order_by="employee_name asc",
        offset=start,
        limit=page_len,
        as_list=True,
    )


@frappe.whitelist()
def get_workshop_employee_name(
    employee, company, target_doctype="Maintenance Job Card"
):
    """Return only the display name of an active Employee in an accessible Company."""
    if not employee or not company:
        frappe.throw(_("Select an Employee and Company."))
    _validate_workshop_employee_lookup_access(company, target_doctype)
    company = company.strip()
    employee_name = frappe.db.get_value(
        "Employee",
        {"name": employee, "company": company, "status": "Active"},
        "employee_name",
    )
    if not employee_name:
        frappe.throw(
            _("Select an active Employee belonging to Company {0}.").format(company)
        )
    return employee_name


def validate_stock_entry_cancellation(doc, method=None):
    """Require cancellation through the owning Maintenance Job Card."""
    job_card = frappe.db.get_value(
        "Maintenance Job Card",
        {"stock_entry": doc.name, "docstatus": 1},
        "name",
    )
    if job_card:
        frappe.throw(
            _(
                "Cancel Maintenance Job Card {0} before cancelling its Stock Entry."
            ).format(job_card)
        )


@frappe.whitelist(methods=["POST"])
def approve_return_to_service(job_card_name):
    """Record the Fleet Manager's independent release approval for a completed job."""
    doc = frappe.get_doc("Maintenance Job Card", job_card_name, for_update=True)
    doc.check_permission("write")
    if not ({"Fleet Manager", "System Manager"} & set(frappe.get_roles())):
        frappe.throw(
            _("Only a Fleet Manager or System Manager can approve Return to Service."),
            frappe.PermissionError,
        )
    if doc.docstatus != 0 or doc.status != "Completed":
        frappe.throw(_("The Maintenance Job Card must be Completed before Return to Service approval."))
    if doc.functional_test_result not in {"Satisfactory", "Not Applicable"}:
        frappe.throw(
            _("Functional Test Result must be Satisfactory or Not Applicable before approval.")
        )
    doc._validate_functional_test_result()
    if not doc.technician_signoff_by or not doc.technician_signoff_at:
        frappe.throw(_("Technician sign-off is required before Return to Service approval."))
    if doc.technician_signoff_by == frappe.session.user:
        frappe.throw(
            _(
                "Return to Service approval must be performed by a different user than the technician who signed off."
            ),
            frappe.PermissionError,
        )
    if doc.return_to_service_status == "Approved":
        frappe.throw(_("Return to Service has already been approved."))

    doc.return_to_service_status = "Approved"
    doc.return_to_service_approved_by = frappe.session.user
    doc.return_to_service_approved_at = now_datetime()
    previous_flag = frappe.flags.get("in_return_to_service_approval_for")
    frappe.flags.in_return_to_service_approval_for = doc.name
    try:
        doc.save()
    finally:
        if previous_flag is None:
            frappe.flags.pop("in_return_to_service_approval_for", None)
        else:
            frappe.flags.in_return_to_service_approval_for = previous_flag
    return doc.name
