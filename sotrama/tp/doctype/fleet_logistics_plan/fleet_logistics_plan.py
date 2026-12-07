import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime, getdate, now_datetime


class FleetLogisticsPlan(Document):
    """Company-scoped, approved allocation plan for fleet logistics operations."""

    def validate(self):
        self._validate_company()
        self._validate_period()
        self._validate_allocations()
        self._validate_submitted_allocations_are_immutable()
        if self.docstatus == 0 and self.status != "Draft":
            frappe.throw(_("A draft Fleet Logistics Plan must remain in Draft status."))
        if self.docstatus == 1 and self.status not in {"Approved", "Completed"}:
            frappe.throw(_("A submitted Fleet Logistics Plan must be Approved or Completed."))
        active_allocations = [
            row for row in self.allocations or [] if row.status != "Cancelled"
        ]
        if self.docstatus == 1 and self.status == "Completed" and (
            not active_allocations
            or not all(row.status == "Completed" for row in active_allocations)
        ):
            frappe.throw(_("A Fleet Logistics Plan can be Completed only when all allocations are completed."))
        if (
            self.docstatus == 1
            and self.status == "Approved"
            and active_allocations
            and all(row.status == "Completed" for row in active_allocations)
        ):
            frappe.throw(_("A plan with all allocations completed must have Completed status."))
        previous = self.get_doc_before_save()
        if (
            self.docstatus == 1
            and previous
            and previous.status == "Completed"
            and self.status == "Approved"
            and not any(row.status == "Cancelled" for row in self.allocations)
        ):
            frappe.throw(_("A Completed plan can return to Approved only when a linked task is cancelled."))
        if self.docstatus == 2 and self.status != "Cancelled":
            frappe.throw(_("A cancelled Fleet Logistics Plan must have Cancelled status."))

    def _validate_submitted_allocations_are_immutable(self):
        if self.docstatus != 1:
            return
        previous = self.get_doc_before_save()
        if not previous:
            return

        current_rows = {row.name: row for row in self.allocations or []}
        previous_names = {row.name for row in previous.allocations or []}
        if set(current_rows) != previous_names:
            frappe.throw(
                _("Allocations cannot be added or removed after a Fleet Logistics Plan is approved.")
            )

        allocation_update = (
            frappe.flags.get("in_logistics_plan_allocation_update_for") == self.name
        )
        immutable_fields = (
            "fleet_vehicle",
            "chauffeur",
            "equipment_operator",
            "planned_start",
            "planned_end",
            "project",
            "cost_center",
            "origin",
            "destination",
            "service_description",
        )
        for previous_row in previous.allocations or []:
            current_row = current_rows[previous_row.name]
            if not allocation_update and (
                current_row.operational_task != previous_row.operational_task
                or current_row.status != previous_row.status
            ):
                frappe.throw(
                    _("Allocation links and statuses are managed by the Operational Task workflow.")
                )
            for fieldname in immutable_fields:
                if current_row.get(fieldname) != previous_row.get(fieldname):
                    frappe.throw(
                        _("An approved allocation cannot change its {0}.").format(
                            frappe.get_meta("Fleet Logistics Plan Allocation").get_label(
                                fieldname
                            )
                        )
                    )

    def before_submit(self):
        if self.status != "Draft":
            frappe.throw(_("Only a Draft Fleet Logistics Plan can be submitted."))
        if not any(row.status != "Cancelled" for row in self.allocations or []):
            frappe.throw(_("Add at least one active fleet allocation before submitting the plan."))
        self._lock_allocation_resources()
        self._validate_external_allocations()
        self.status = "Approved"
        self.approved_by = frappe.session.user
        self.approved_on = now_datetime()

    def before_cancel(self):
        linked_tasks = frappe.get_all(
            "Operational Task",
            filters={"logistics_plan": self.name, "docstatus": ["<", 2]},
            fields=["name"],
            limit=10,
        )
        if linked_tasks:
            frappe.throw(
                _("Cancel linked Operational Tasks before cancelling this plan: {0}").format(
                    ", ".join(task.name for task in linked_tasks)
                )
            )

    def on_cancel(self):
        self.db_set("status", "Cancelled", update_modified=False)

    def _validate_company(self):
        if not self.company:
            frappe.throw(_("Company is required for a Fleet Logistics Plan."))
        from sotrama.tp.settings import validate_company_access

        validate_company_access(self.company, "Fleet Logistics Plan")

    def _validate_period(self):
        if self.plan_type == "Project" and not self.project:
            frappe.throw(_("Project is required when the Plan Type is Project."))
        if not self.period_start or not self.period_end:
            return
        if getdate(self.period_end) < getdate(self.period_start):
            frappe.throw(_("Plan Period End cannot be before Plan Period Start."))

    def _validate_allocations(self):
        from sotrama.tp.validation import (
            validate_active_driver,
            validate_linked_document_read_permission,
            validate_submitted_vehicle,
        )

        seen_tasks = set()
        intervals_by_resource = {}

        for row in self.allocations or []:
            if row.status == "Cancelled":
                continue
            vehicle = validate_submitted_vehicle(
                row.fleet_vehicle, fields=("vehicle_status",)
            )
            if vehicle.company != self.company:
                frappe.throw(
                    _("Fleet Vehicle {0} must belong to the same Company as this plan.").format(
                        row.fleet_vehicle
                    )
                )
            if vehicle.vehicle_status in {
                "Out of Service",
                "Under Repair",
                "Retired",
                "Scrapped",
            }:
                frappe.throw(
                    _("Fleet Vehicle {0} is {1} and cannot be allocated.").format(
                        row.fleet_vehicle, vehicle.vehicle_status
                    )
                )

            for driver_field in ("chauffeur", "equipment_operator"):
                driver_name = row.get(driver_field)
                if driver_name:
                    validate_active_driver(driver_name, self.company)

            if not row.planned_start or not row.planned_end:
                frappe.throw(_("Planned Start and Planned End are required for every allocation."))
            planned_start = get_datetime(row.planned_start)
            planned_end = get_datetime(row.planned_end)
            row.allocation_title = (
                f"{row.fleet_vehicle} | {planned_start:%Y-%m-%d %H:%M} - "
                f"{planned_end:%Y-%m-%d %H:%M}"
            )
            if planned_end <= planned_start:
                frappe.throw(_("Planned End must be after Planned Start."))
            if self.period_start and getdate(planned_start) < getdate(self.period_start):
                frappe.throw(_("An allocation cannot start before the plan period."))
            if self.period_end and getdate(planned_end) > getdate(self.period_end):
                frappe.throw(_("An allocation cannot end after the plan period."))

            if self.project:
                if row.project and row.project != self.project:
                    frappe.throw(_("Allocation Project must match the Fleet Logistics Plan Project."))
                row.project = self.project

            if row.project:
                validate_linked_document_read_permission("Project", row.project)
                project_company = frappe.db.get_value("Project", row.project, "company")
                if project_company and project_company != self.company:
                    frappe.throw(
                        _("Project {0} belongs to another Company.").format(row.project)
                    )

            if row.cost_center:
                validate_linked_document_read_permission("Cost Center", row.cost_center)
                cost_center_company = frappe.db.get_value(
                    "Cost Center", row.cost_center, "company"
                )
                if cost_center_company and cost_center_company != self.company:
                    frappe.throw(
                        _("Cost Center {0} belongs to another Company.").format(
                            row.cost_center
                        )
                    )

            if row.operational_task:
                if row.operational_task in seen_tasks:
                    frappe.throw(_("An Operational Task can be linked only once per plan."))
                seen_tasks.add(row.operational_task)
                task = frappe.db.get_value(
                    "Operational Task",
                    row.operational_task,
                    [
                        "company",
                        "vehicle",
                        "logistics_plan",
                        "logistics_plan_allocation",
                        "docstatus",
                        "status",
                    ],
                    as_dict=True,
                )
                if (
                    not task
                    or task.company != self.company
                    or task.vehicle != row.fleet_vehicle
                    or task.logistics_plan != self.name
                    or task.logistics_plan_allocation != row.name
                    or (task.docstatus == 2 and row.status != "Cancelled")
                ):
                    frappe.throw(
                        _("Operational Task {0} does not match this plan allocation.").format(
                            row.operational_task
                        )
                    )

                if row.status == "Completed" and (
                    task.docstatus != 1 or task.status != "Completed"
                ):
                    frappe.throw(
                        _("A completed allocation must be linked to a submitted Operational Task.")
                    )
                if row.status == "Cancelled" and task.docstatus != 2:
                    frappe.throw(
                        _("A cancelled allocation must be linked to a cancelled Operational Task.")
                    )
                if task.docstatus == 1 and (
                    row.status != "Completed" or task.status != "Completed"
                ):
                    frappe.throw(
                        _("A submitted Operational Task must have a Completed allocation status.")
                    )
                if task.docstatus == 0 and row.status != "Planned":
                    frappe.throw(
                        _("A draft Operational Task must have a Planned allocation status.")
                    )

            resources = [("Fleet Vehicle", row.fleet_vehicle)]
            resources.extend(
                ("Fleet Driver", driver_name)
                for driver_name in {row.chauffeur, row.equipment_operator}
                if driver_name
            )
            for doctype, resource_name in resources:
                interval = intervals_by_resource.setdefault((doctype, resource_name), [])
                for previous_start, previous_end in interval:
                    if planned_start < previous_end and previous_start < planned_end:
                        if doctype == "Fleet Vehicle":
                            frappe.throw(
                                _("Fleet Vehicle {0} has overlapping allocations in this plan.").format(
                                    resource_name
                                )
                            )
                        frappe.throw(
                            _("Driver {0} has overlapping allocations in this plan.").format(
                                resource_name
                            )
                        )
                interval.append((planned_start, planned_end))

    def _lock_allocation_resources(self):
        """Lock each assigned vehicle/driver in a stable order before reserving it."""
        resources = set()
        for row in self.allocations or []:
            if row.status == "Cancelled":
                continue
            if row.fleet_vehicle:
                resources.add(("Fleet Vehicle", row.fleet_vehicle))
            for fieldname in ("chauffeur", "equipment_operator"):
                if row.get(fieldname):
                    resources.add(("Fleet Driver", row.get(fieldname)))

        from sotrama.tp.validation import validate_active_driver

        for doctype, name in sorted(resources):
            if doctype == "Fleet Vehicle":
                resource = frappe.db.get_value(
                    doctype,
                    name,
                    ["company", "docstatus", "vehicle_status"],
                    as_dict=True,
                    for_update=True,
                )
                if not resource or resource.docstatus != 1:
                    frappe.throw(_("Select a submitted Fleet Vehicle."))
                if resource.company != self.company:
                    frappe.throw(
                        _("Fleet Vehicle {0} must belong to the same Company as this plan.").format(
                            name
                        )
                    )
                if resource.vehicle_status in {
                    "Out of Service",
                    "Under Repair",
                    "Retired",
                    "Scrapped",
                }:
                    frappe.throw(
                        _("Fleet Vehicle {0} is {1} and cannot be allocated.").format(
                            name, resource.vehicle_status
                        )
                    )
            else:
                resource = frappe.db.get_value(
                    doctype,
                    name,
                    ["company", "docstatus", "status"],
                    as_dict=True,
                    for_update=True,
                )
                if (
                    not resource
                    or resource.docstatus != 1
                    or resource.status != "Active"
                ):
                    frappe.throw(
                        _("Driver {0} must be a submitted, Active Driver before assignment.").format(
                            name
                        )
                    )
                if resource.company != self.company:
                    frappe.throw(
                        _("Driver {0} must belong to the same Company as this plan.").format(
                            name
                        )
                    )
                validate_active_driver(name, self.company)

    def _get_submitted_allocations_for_resources(self, vehicle_names, driver_names):
        """Fetch current submitted allocations for the locked resources."""
        if not vehicle_names and not driver_names:
            return []

        plan = frappe.qb.DocType("Fleet Logistics Plan")
        allocation = frappe.qb.DocType("Fleet Logistics Plan Allocation")
        resource_filters = []
        if vehicle_names:
            resource_filters.append(allocation.fleet_vehicle.isin(sorted(vehicle_names)))
        if driver_names:
            resource_filters.append(
                allocation.chauffeur.isin(sorted(driver_names))
                | allocation.equipment_operator.isin(sorted(driver_names))
            )
        resource_filter = resource_filters[0]
        for condition in resource_filters[1:]:
            resource_filter = resource_filter | condition

        query = (
            frappe.qb.from_(allocation)
            .inner_join(plan)
            .on(allocation.parent == plan.name)
            .select(
                allocation.parent,
                allocation.name,
                allocation.fleet_vehicle,
                allocation.chauffeur,
                allocation.equipment_operator,
                allocation.planned_start,
                allocation.planned_end,
            )
            .where(
                (plan.docstatus == 1)
                & (plan.name != self.name)
                & (allocation.parenttype == "Fleet Logistics Plan")
                & (allocation.parentfield == "allocations")
                & (allocation.status != "Cancelled")
                & resource_filter
            )
            .for_update()
        )
        return query.run(as_dict=True)

    def _validate_external_allocations(self):
        """Prevent simultaneous assignments across different approved plans."""
        current_resources = []
        vehicle_names = set()
        driver_names = set()
        for row in self.allocations or []:
            if row.status == "Cancelled":
                continue
            resources = {("Fleet Vehicle", row.fleet_vehicle)} if row.fleet_vehicle else set()
            resources.update(
                ("Fleet Driver", driver_name)
                for driver_name in {row.chauffeur, row.equipment_operator}
                if driver_name
            )
            current_resources.append((row, resources))
            vehicle_names.update(
                name for doctype, name in resources if doctype == "Fleet Vehicle"
            )
            driver_names.update(
                name for doctype, name in resources if doctype == "Fleet Driver"
            )

        existing_allocations = self._get_submitted_allocations_for_resources(
            vehicle_names, driver_names
        )
        for row, row_resources in current_resources:
            start = get_datetime(row.planned_start)
            end = get_datetime(row.planned_end)
            for existing in existing_allocations:
                if not existing.planned_start or not existing.planned_end:
                    continue
                existing_start = get_datetime(existing.planned_start)
                existing_end = get_datetime(existing.planned_end)
                if start >= existing_end or existing_start >= end:
                    continue
                existing_resources = {
                    ("Fleet Vehicle", existing.fleet_vehicle)
                } if existing.fleet_vehicle else set()
                existing_resources.update(
                    ("Fleet Driver", driver_name)
                    for driver_name in {
                        existing.chauffeur,
                        existing.equipment_operator,
                    }
                    if driver_name
                )
                conflict = row_resources & existing_resources
                if conflict:
                    resource_type, _resource_name = sorted(conflict)[0]
                    if resource_type == "Fleet Vehicle":
                        frappe.throw(
                            _("Fleet Vehicle has an overlapping allocation in another approved plan.")
                        )
                    frappe.throw(
                        _("Driver has an overlapping allocation in another approved plan.")
                    )


def update_logistics_plan_allocation(plan_name, task_name, status):
    """Link a submitted/cancelled task to its unique approved plan allocation."""
    if status not in {"Completed", "Cancelled"}:
        frappe.throw(_("Only completed or cancelled tasks can update a logistics allocation."))

    plan = frappe.get_doc("Fleet Logistics Plan", plan_name, for_update=True)
    task = frappe.get_doc("Operational Task", task_name)
    if (
        plan.docstatus != 1
        or task.logistics_plan != plan.name
        or task.company != plan.company
    ):
        frappe.throw(_("Operational Task and Fleet Logistics Plan must belong to the same Company and plan."))
    if (status == "Completed" and (task.docstatus != 1 or task.status != "Completed")) or (
        status == "Cancelled" and task.docstatus != 2
    ):
        frappe.throw(_("Operational Task status does not match the requested allocation update."))

    matches = [
        row
        for row in plan.allocations
        if row.name == task.logistics_plan_allocation
        and row.fleet_vehicle == task.vehicle
        and row.operational_task in (None, "", task_name)
    ]
    if len(matches) != 1:
        frappe.throw(
            _(
                "Operational Task {0} must match exactly one allocation in Fleet Logistics Plan {1}."
            ).format(task_name, plan_name)
        )

    allocation = matches[0]
    allocation.operational_task = task_name
    allocation.status = status
    active_allocations = [
        row for row in plan.allocations if row.status != "Cancelled"
    ]
    if status == "Completed" and active_allocations and all(
        row.status == "Completed" for row in active_allocations
    ):
        plan.status = "Completed"
    elif status == "Cancelled":
        plan.status = (
            "Completed"
            if active_allocations and all(row.status == "Completed" for row in active_allocations)
            else "Approved"
        )
    previous_flag = frappe.flags.get("in_logistics_plan_allocation_update_for")
    frappe.flags.in_logistics_plan_allocation_update_for = plan.name
    try:
        plan.save(ignore_permissions=True)
    finally:
        if previous_flag is None:
            frappe.flags.pop("in_logistics_plan_allocation_update_for", None)
        else:
            frappe.flags.in_logistics_plan_allocation_update_for = previous_flag
