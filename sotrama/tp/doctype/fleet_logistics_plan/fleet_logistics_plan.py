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
        if self.docstatus == 0 and self.status != "Draft":
            frappe.throw(_("A draft Fleet Logistics Plan must remain in Draft status."))
        if self.docstatus == 1 and self.status not in {"Approved", "Completed"}:
            frappe.throw(_("A submitted Fleet Logistics Plan must be Approved or Completed."))
        if self.docstatus == 1 and self.status == "Completed" and not all(
            row.status == "Completed" for row in self.allocations
        ):
            frappe.throw(_("A Fleet Logistics Plan can be Completed only when all allocations are completed."))
        if self.docstatus == 1 and self.status == "Approved" and all(
            row.status == "Completed" for row in self.allocations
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

    def before_submit(self):
        if self.status != "Draft":
            frappe.throw(_("Only a Draft Fleet Logistics Plan can be submitted."))
        if not self.allocations:
            frappe.throw(_("Add at least one fleet allocation before submitting the plan."))
        self.status = "Approved"
        self.approved_by = frappe.session.user
        self.approved_on = now_datetime()

    def before_cancel(self):
        linked_tasks = frappe.get_all(
            "Operational Task",
            filters={"logistics_plan": self.name, "docstatus": ["<", 2]},
            fields=["name"],
            limit_page_length=10,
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
        intervals_by_vehicle = {}

        for row in self.allocations or []:
            vehicle = validate_submitted_vehicle(
                row.fleet_vehicle, fields=("vehicle_status",)
            )
            if vehicle.company and vehicle.company != self.company:
                frappe.throw(
                    _("Fleet Vehicle {0} belongs to another Company.").format(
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

            interval = intervals_by_vehicle.setdefault(row.fleet_vehicle, [])
            for previous_start, previous_end in interval:
                if planned_start < previous_end and previous_start < planned_end:
                    frappe.throw(
                        _("Fleet Vehicle {0} has overlapping allocations in this plan.").format(
                            row.fleet_vehicle
                        )
                    )
            interval.append((planned_start, planned_end))


def update_logistics_plan_allocation(plan_name, task_name, status):
    """Link a submitted/cancelled task to its unique approved plan allocation."""
    plan = frappe.get_doc("Fleet Logistics Plan", plan_name)
    task = frappe.get_doc("Operational Task", task_name)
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
    if status == "Completed" and all(
        row.status == "Completed" for row in plan.allocations
    ):
        plan.status = "Completed"
    elif plan.status == "Completed" and status == "Cancelled":
        plan.status = "Approved"
    plan.save(ignore_permissions=True)
