import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_datetime, getdate, now_datetime, today


class OperationalTask(Document):
    """
    Operational Task — links a vehicle to a specific work assignment
    (road paving, bridge construction, transport, etc.) with the
    staff members involved. Tracks planned vs actual hours, costs,
    and outputs.
    """

    def validate(self):
        self._validate_dates()
        self._validate_vehicle()
        self._validate_equipment_operator()
        self._validate_logistics_plan()
        self._validate_material_request()
        self._validate_engine_hours()
        self._populate_start_meter_readings()
        self._validate_completion_readings()
        from sotrama.tp.settings import validate_company_access

        validate_company_access(self.company, "Operational Task")
        self._validate_supervisor()
        self._calculate_actuals()

    def on_submit(self):
        self._record_vehicle_meter_readings()
        if self.logistics_plan:
            from sotrama.tp.doctype.fleet_logistics_plan.fleet_logistics_plan import (
                update_logistics_plan_allocation,
            )

            update_logistics_plan_allocation(self.logistics_plan, self.name, "Completed")

    def on_cancel(self):
        if self.logistics_plan:
            from sotrama.tp.doctype.fleet_logistics_plan.fleet_logistics_plan import (
                update_logistics_plan_allocation,
            )

            update_logistics_plan_allocation(self.logistics_plan, self.name, "Cancelled")

    def before_submit(self):
        self._validate_ready_for_submission()
        if not (self.requester_name or "").strip() or not (
            self.requester_function or ""
        ).strip():
            frappe.throw(
                _("Requester Name and Requester Function are required before submitting an Operational Task.")
            )
        frappe.get_doc("Fleet Vehicle", self.vehicle, for_update=True)
        self._validate_vehicle()
        self._validate_equipment_operator()
        self._validate_logistics_plan()
        self._validate_material_request()
        self._validate_transport_regulatory_applicability()
        self._populate_start_meter_readings()
        self._validate_completion_readings()
        if not self.service_performed:
            frappe.throw(_("Record the service performed before submitting an Operational Task."))
        if self.logistics_operation_type not in {"Transport", "Lifting", "Handling", "Other"}:
            frappe.throw(_("Select the Logistics Operation Type before submitting an Operational Task."))
        if self.logistics_operation_type == "Other" and not (self.logistics_operation_other or "").strip():
            frappe.throw(_("Specify the Logistics Operation Type when Other is selected."))
        if self.service_done not in {"Yes", "No"}:
            frappe.throw(_("Record whether the requested service was completed before submitting an Operational Task."))

    def _validate_ready_for_submission(self):
        if self.status != "Completed":
            frappe.throw(_("Only completed Operational Tasks can be submitted."))

    def _populate_start_meter_readings(self):
        """Snapshot the approved meter ledger at the actual task start time."""
        if self.status not in {"In Progress", "Completed"}:
            return
        if not self.start_date:
            frappe.throw(
                _("Start Date is required when an Operational Task is In Progress or Completed.")
            )

        from sotrama.tp.doctype.vehicle_meter_reading.vehicle_meter_reading import (
            get_meter_reading_at,
        )

        for meter_type, fieldname in (
            ("Odometer", "start_odometer"),
            ("Engine Hours", "start_engine_hours"),
        ):
            reading = get_meter_reading_at(self.vehicle, meter_type, self.start_date)
            vehicle_meter_field = {
                "Odometer": "current_odometer",
                "Engine Hours": "current_engine_hours",
            }[meter_type]
            meter_is_tracked = (
                frappe.db.get_value("Fleet Vehicle", self.vehicle, vehicle_meter_field)
                not in (None, "")
                or frappe.db.exists(
                    "Vehicle Meter Reading",
                    {
                        "vehicle": self.vehicle,
                        "meter_type": meter_type,
                        "docstatus": 1,
                    },
                )
            )
            if meter_is_tracked and not reading:
                frappe.throw(
                    _(
                        "No approved {0} reading exists at or before the task start. Record a manual reading first."
                    ).format(meter_type)
                )
            self.set(fieldname, reading.reading if reading else None)

    def _validate_completion_readings(self):
        if self.status != "Completed":
            return
        if not self.start_date:
            frappe.throw(_("Start Date is required before completing an Operational Task."))
        if not self.end_date:
            frappe.throw(_("End Date is required before completing an Operational Task."))
        if get_datetime(self.end_date) <= get_datetime(self.start_date):
            frappe.throw(_("End Date must be after Start Date."))

        for meter_type, start_field, end_field in (
            ("Odometer", "start_odometer", "end_odometer"),
            ("Engine Hours", "start_engine_hours", "end_engine_hours"),
        ):
            start_value = self.get(start_field)
            end_value = self.get(end_field)
            if start_value in (None, ""):
                if end_value not in (None, ""):
                    frappe.throw(
                        _(
                            "An approved {0} reading must exist at task start before an end reading can be recorded."
                        ).format(meter_type)
                    )
                continue
            if end_value in (None, ""):
                frappe.throw(
                    _("End {0} is required to complete this task.").format(meter_type)
                )
            if flt(end_value) < flt(start_value):
                frappe.throw(
                    _("End {0} cannot be less than the approved start reading.").format(
                        meter_type
                    )
                )

    def _validate_transport_regulatory_applicability(self):
        """Require an explicit, evidenced decision before regulated transport."""
        if self.task_type != "Transport":
            return

        if not self.origin or not self.destination:
            frappe.throw(_("Origin and Destination are required for a Transport task."))

        if not self.transport_kind or self.transport_basis not in {
            "For-Hire Transport",
            "Own-Account Transport",
        }:
            frappe.throw(
                _(
                    "Select the Transport Activity and Transport Basis before submission."
                )
            )

        if self.transport_regulatory_status == "To Be Confirmed":
            frappe.throw(
                _(
                    "Confirm transport regulatory applicability with the competent authority before submitting this task."
                )
            )

        if self.transport_regulatory_status not in {
            "Regulated",
            "Officially Confirmed Not Subject",
        }:
            frappe.throw(_("Select a valid Regulatory Applicability decision."))

        authority_decision_required = (
            self.transport_basis == "Own-Account Transport"
            or self.transport_regulatory_status
            == "Officially Confirmed Not Subject"
        )
        if authority_decision_required and not all(
            (
                self.transport_authority_reference,
                self.transport_authority_decision_date,
                self.transport_authority_evidence,
            )
        ):
            frappe.throw(
                _(
                    "A written authority reference, decision date and evidence attachment are required for this transport applicability decision."
                )
            )

        if authority_decision_required and getdate(
            self.transport_authority_decision_date
        ) > getdate(today()):
            frappe.throw(_("The authority decision date cannot be in the future."))

        if authority_decision_required:
            self._validate_transport_authority_evidence()

        if self.transport_regulatory_status == "Regulated":
            if not self.driver:
                frappe.throw(_("A Driver is required for regulated transport."))
            from sotrama.tp.validation import (
                validate_professional_transport_certificate,
            )

            validate_professional_transport_certificate(
                self.driver, self.transport_kind
            )

    def _validate_transport_authority_evidence(self):
        """Require a real, readable File attached to this exact evidence field."""
        evidence_fields = ["name", "file_url"]
        if frappe.db.has_column("File", "is_remote_file"):
            evidence_fields.append("is_remote_file")
        evidence = frappe.db.get_value(
            "File",
            {
                "file_url": self.transport_authority_evidence,
                "attached_to_doctype": self.doctype,
                "attached_to_name": self.name,
                "attached_to_field": "transport_authority_evidence",
            },
            evidence_fields,
            as_dict=True,
        )
        if (
            not evidence
            or evidence.get("is_remote_file")
            or (evidence.get("file_url") or "").startswith(("http://", "https://"))
        ):
            frappe.throw(
                _(
                    "Authority evidence must be an uploaded file attached to this Operational Task, not a remote link or an arbitrary URL."
                )
            )
        frappe.has_permission("File", "read", doc=evidence.name, throw=True)

    def _validate_dates(self):
        if (
            self.start_date
            and self.end_date
            and get_datetime(self.end_date) < get_datetime(self.start_date)
        ):
            frappe.throw(_("End Date cannot be before Start Date"))
        if self.status in {"In Progress", "Completed"} and self.start_date and get_datetime(self.start_date) > now_datetime():
            frappe.throw(_("Actual Start Date cannot be in the future."))
        if self.status == "In Progress" and self.end_date:
            frappe.throw(_("End Date can only be recorded when the task is Completed."))
        if self.status == "Completed" and self.end_date and get_datetime(self.end_date) > now_datetime():
            frappe.throw(_("End Date cannot be in the future for a completed task."))

    def _calculate_actuals(self):
        for fieldname in ("start_odometer", "end_odometer"):
            value = self.get(fieldname)
            if value not in (None, "") and flt(value) < 0:
                frappe.throw(
                    _("{0} cannot be negative.").format(
                        frappe.get_meta(self.doctype).get_label(fieldname)
                    )
                )
        if self.start_date and self.end_date:
            seconds = frappe.utils.time_diff_in_seconds(self.end_date, self.start_date)
            self.actual_hours = round(max(seconds, 0) / 3600, 2)
        if self.start_odometer not in (None, "") and self.end_odometer not in (
            None,
            "",
        ):
            if flt(self.end_odometer) < flt(self.start_odometer):
                frappe.throw(_("End Odometer cannot be less than Start Odometer"))
            self.distance_covered = round(
                flt(self.end_odometer) - flt(self.start_odometer), 2
            )

    def _validate_engine_hours(self):
        for fieldname in ("start_engine_hours", "end_engine_hours"):
            value = self.get(fieldname)
            if value not in (None, "") and flt(value) < 0:
                frappe.throw(
                    _("{0} cannot be negative.").format(
                        frappe.get_meta(self.doctype).get_label(fieldname)
                    )
                )
        if (
            self.start_engine_hours not in (None, "")
            and self.end_engine_hours not in (None, "")
            and flt(self.end_engine_hours) < flt(self.start_engine_hours)
        ):
            frappe.throw(
                _(
                    "End Engine Hours cannot be less than Start Engine Hours."
                )
            )
        if (
            self.status == "Completed"
            and self.start_engine_hours not in (None, "")
            and self.end_engine_hours in (None, "")
        ):
            frappe.throw(
                _(
                    "End Engine Hours are required when a completed task records Start Engine Hours."
                )
            )

    def _validate_supervisor(self):
        """A task supervisor must be active and belong to the task's Vehicle Company."""
        from sotrama.tp.validation import validate_active_company_employee

        validate_active_company_employee(
            self.company,
            self.supervisor,
            label=_("The Task Supervisor"),
            doctype="Operational Task",
        )

    def _validate_vehicle(self):
        if not self.vehicle:
            frappe.throw(_("Vehicle is required"))
        if self.vehicle:
            from sotrama.tp.validation import validate_submitted_vehicle

            vehicle = validate_submitted_vehicle(
                self.vehicle, fields=("vehicle_status",)
            )
            if vehicle.company:
                from sotrama.tp.settings import validate_company_access

                validate_company_access(vehicle.company, "Fleet Vehicle")
            vehicle_status = vehicle.vehicle_status
            previous_getter = getattr(self, "get_doc_before_save", None)
            previous = previous_getter() if callable(previous_getter) else None
            vehicle_changed = (
                not previous
                or getattr(self, "_action", None) == "submit"
                or previous.vehicle != self.vehicle
            )
            unavailable_statuses = {
                "Out of Service",
                "Under Repair",
                "Retired",
                "Scrapped",
            }
            if vehicle_changed and vehicle_status in unavailable_statuses:
                frappe.throw(
                    _("Vehicle {0} cannot be assigned while its status is {1}.").format(
                        self.vehicle, vehicle_status
                    )
                )
            vehicle_company = vehicle.company
            if self.company and vehicle_company and self.company != vehicle_company:
                frappe.throw(
                    _("Operational Task Company must match its Vehicle Company.")
                )
            self.company = vehicle_company or self.company

        if self.project and self.company:
            from sotrama.tp.validation import validate_linked_document_read_permission

            validate_linked_document_read_permission("Project", self.project)
            project_company = frappe.db.get_value("Project", self.project, "company")
            if project_company:
                from sotrama.tp.settings import validate_company_access

                validate_company_access(project_company, "Project")
            if project_company and project_company != self.company:
                frappe.throw(
                    _("Project {0} belongs to Company {1}, not {2}.").format(
                        self.project, project_company, self.company
                    )
                )

        if self.task_type != "Transport" and any(
            (
                self.transport_kind,
                self.transport_basis,
                self.transport_regulatory_status not in (None, "", "To Be Confirmed"),
                self.transport_authority_reference,
                self.transport_authority_decision_date,
                self.transport_authority_evidence,
            )
        ):
            frappe.throw(
                _("Transport regulatory fields can only be set for a Transport task.")
            )
        if self.task_type == "Transport" and (
            not self.transport_kind or not self.transport_basis
        ):
            frappe.throw(
                _("Select the Transport Activity and Transport Basis for this task.")
            )

        previous = self.get_doc_before_save()
        assignment_changed = not previous or any(
            previous.get(fieldname) != self.get(fieldname)
            for fieldname in (
                "vehicle",
                "driver",
                "equipment_operator",
                "task_type",
                "transport_kind",
                "logistics_plan",
                "logistics_plan_allocation",
            )
        )
        if self.driver and (
            not previous
            or self.docstatus == 0
            or getattr(self, "_action", None) == "submit"
            or assignment_changed
        ):
            from sotrama.tp.validation import validate_active_driver

            validate_active_driver(self.driver, self.company)

    def _validate_equipment_operator(self):
        if not self.equipment_operator:
            return
        from sotrama.tp.validation import validate_active_driver

        validate_active_driver(self.equipment_operator, self.company)

    def _validate_logistics_plan(self):
        if not self.logistics_plan:
            orphaned_fields = (
                "logistics_plan_allocation",
                "logistics_allocation_title",
                "logistics_visa_by",
                "logistics_visa_at",
            )
            for fieldname in orphaned_fields:
                if self.get(fieldname):
                    frappe.throw(
                        _("{0} cannot be set without a Fleet Logistics Plan.").format(
                            frappe.get_meta(self.doctype).get_label(fieldname)
                        )
                    )
            return

        from sotrama.tp.validation import validate_linked_document_read_permission

        validate_linked_document_read_permission(
            "Fleet Logistics Plan", self.logistics_plan
        )
        plan = frappe.get_doc("Fleet Logistics Plan", self.logistics_plan)
        if plan.docstatus != 1 or plan.status not in {"Approved", "Completed"}:
            frappe.throw(_("Select an approved Fleet Logistics Plan."))
        if plan.company != self.company:
            frappe.throw(_("Fleet Logistics Plan Company must match the task Company."))
        self.logistics_visa_by = plan.approved_by
        self.logistics_visa_at = plan.approved_on

        if not self.logistics_plan_allocation:
            frappe.throw(_("Select the planned allocation for this Operational Task."))
        allocation = next(
            (
                row
                for row in plan.allocations
                if row.name == self.logistics_plan_allocation
            ),
            None,
        )
        if not allocation:
            frappe.throw(
                _("The selected allocation does not belong to the selected Fleet Logistics Plan.")
            )
        if allocation.fleet_vehicle != self.vehicle:
            frappe.throw(_("The planned allocation Fleet Vehicle must match the task Vehicle."))
        self._validate_allocation_execution_window(allocation)
        if allocation.operational_task == self.name and plan.status == "Completed":
            pass
        elif plan.status == "Completed":
            frappe.throw(_("A completed Fleet Logistics Plan cannot accept another task."))
        if allocation.status == "Cancelled":
            frappe.throw(_("The selected Fleet Logistics Plan allocation is Cancelled."))
        if allocation.operational_task and allocation.operational_task != self.name:
            frappe.throw(
                _("This logistics allocation is already linked to another task. Create a new allocation.")
            )

        if allocation.chauffeur:
            if self.driver and self.driver != allocation.chauffeur:
                frappe.throw(_("Task Chauffeur must match the approved logistics allocation."))
            self.driver = allocation.chauffeur
        if allocation.equipment_operator:
            if (
                self.equipment_operator
                and self.equipment_operator != allocation.equipment_operator
            ):
                frappe.throw(
                    _("Task Equipment Operator must match the approved logistics allocation.")
                )
            self.equipment_operator = allocation.equipment_operator
        if self.mission_order_reference and self.mission_order_reference != plan.mission_order_reference:
            frappe.throw(_("Mission Order Reference must match the selected Fleet Logistics Plan."))
        self.mission_order_reference = plan.mission_order_reference or None
        for fieldname in ("origin", "destination"):
            planned_value = allocation.get(fieldname)
            if planned_value:
                if self.get(fieldname) and self.get(fieldname) != planned_value:
                    frappe.throw(
                        _("Task {0} must match the approved logistics allocation.").format(
                            fieldname.replace("_", " ").title()
                        )
                    )
                self.set(fieldname, planned_value)
        if not self.task_description:
            self.task_description = allocation.service_description
        self.logistics_allocation_title = allocation.allocation_title
        if allocation.project:
            if self.project and self.project != allocation.project:
                frappe.throw(_("Task Project must match the approved logistics allocation."))
            self.project = allocation.project

        from sotrama.tp.validation import validate_active_driver

        for driver_field in ("driver", "equipment_operator"):
            if self.get(driver_field):
                validate_active_driver(self.get(driver_field), self.company)

    def _validate_material_request(self):
        if not self.material_request:
            return

        from sotrama.tp.validation import validate_linked_document_read_permission

        validate_linked_document_read_permission("Material Request", self.material_request)
        request_company = frappe.db.get_value(
            "Material Request", self.material_request, "company"
        )
        if not request_company or request_company != self.company:
            frappe.throw(
                _("Internal Material Request must belong to the same Company as the task.")
            )

    def _validate_allocation_execution_window(self, allocation):
        planned_start = get_datetime(allocation.planned_start)
        planned_end = get_datetime(allocation.planned_end)
        if getdate(planned_start) > getdate(self.task_date) or getdate(
            planned_end
        ) < getdate(self.task_date):
            frappe.throw(_("Task Date must fall within the planned allocation dates."))

        if self.status in {"In Progress", "Completed"} and self.start_date:
            actual_start = get_datetime(self.start_date)
            if actual_start < planned_start or actual_start >= planned_end:
                frappe.throw(
                    _("Actual Start Date must fall within the planned allocation time window.")
                )

        if self.status == "Completed" and self.end_date:
            actual_end = get_datetime(self.end_date)
            if actual_end > planned_end:
                frappe.throw(
                    _("Actual End Date cannot be after the planned allocation end time.")
                )

    def _record_vehicle_meter_readings(self):
        """Append actual end readings to the immutable vehicle meter history."""
        if not self.vehicle:
            return
        from sotrama.tp.doctype.vehicle_meter_reading.vehicle_meter_reading import (
            record_vehicle_meter_reading,
        )

        if self.end_date:
            reading_datetime = get_datetime(self.end_date)
        elif getdate(self.task_date) == getdate(today()):
            reading_datetime = now_datetime()
        else:
            reading_datetime = get_datetime(f"{self.task_date} 23:59:59")
        for meter_type, fieldname in (
            ("Odometer", "end_odometer"),
            ("Engine Hours", "end_engine_hours"),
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
                source_type="Operational Task",
                source_doctype=self.doctype,
                source_document=self.name,
            )


@frappe.whitelist()
def get_logistics_plan_allocations(plan_name):
    """Return safe, selectable allocations from an approved company plan."""
    frappe.has_permission("Operational Task", "create", throw=True)
    from sotrama.tp.validation import validate_linked_document_read_permission

    validate_linked_document_read_permission("Fleet Logistics Plan", plan_name)
    plan = frappe.get_doc("Fleet Logistics Plan", plan_name)
    if plan.docstatus != 1 or plan.status != "Approved":
        frappe.throw(_("Select an approved Fleet Logistics Plan."))

    allocations = []
    for row in plan.allocations:
        # Allocation links are an audit trail. A cancelled task does not make
        # its allocation reusable; a replacement task needs a new allocation.
        if row.status == "Cancelled" or row.operational_task:
            continue
        allocations.append(
            {
                "name": row.name,
                "allocation_title": row.allocation_title,
                "fleet_vehicle": row.fleet_vehicle,
                "chauffeur": row.chauffeur,
                "equipment_operator": row.equipment_operator,
                "project": row.project,
                "origin": row.origin,
                "destination": row.destination,
                "service_description": row.service_description,
            }
        )

    return {
        "mission_order_reference": plan.mission_order_reference,
        "allocations": allocations,
    }
