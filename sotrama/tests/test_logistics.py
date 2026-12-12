import uuid
from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, getdate, now_datetime

from sotrama.tests.helpers import _call_controller_method, _get_test_company
from sotrama.tp.doctype.fleet_logistics_plan.fleet_logistics_plan import (
    FleetLogisticsPlan,
    update_logistics_plan_allocation,
)
from sotrama.tp.doctype.operational_task.operational_task import (
    OperationalTask,
    get_logistics_plan_allocations,
)


class TestFleetLogisticsPlan(IntegrationTestCase):
    def _create_submitted_vehicle(self, company):
        vehicle = frappe.new_doc("Fleet Vehicle")
        vehicle.company = company
        vehicle.license_plate = f"LOG-{uuid.uuid4().hex[:8].upper()}"
        vehicle.vehicle_category = "Truck"
        vehicle.insert(ignore_permissions=True)
        vehicle.submit()
        return vehicle

    def _create_submitted_driver(self, company):
        driver = frappe.new_doc("Fleet Driver")
        driver.driver_name = f"Logistics Test {uuid.uuid4().hex[:8]}"
        driver.company = company
        driver.status = "Active"
        driver.insert(ignore_permissions=True)
        driver.submit()
        return driver

    def _new_plan(self, company, vehicle, start, end, *, chauffeur=None, operator=None):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.plan_title = f"Logistics integration {uuid.uuid4().hex[:8]}"
        plan.company = company
        plan.period_start = getdate(start)
        plan.period_end = getdate(end)
        plan.plan_type = "Custom"
        plan.append(
            "allocations",
            {
                "fleet_vehicle": vehicle,
                "chauffeur": chauffeur,
                "equipment_operator": operator,
                "planned_start": start,
                "planned_end": end,
            },
        )
        return plan

    def _future_work_window(self):
        start = add_to_date(now_datetime(), days=1).replace(
            hour=8, minute=0, second=0, microsecond=0
        )
        return start

    def test_task_allocation_update_rejects_cross_company_or_wrong_plan_tasks(self):
        plan = frappe._dict(
            name="FLP-TEST-002",
            company="COMPANY-A",
            docstatus=1,
            status="Approved",
            allocations=[
                frappe._dict(
                    name="ALLOC-001",
                    fleet_vehicle="VEH-001",
                    operational_task=None,
                    status="Planned",
                )
            ],
        )
        plan.save = Mock()
        task = frappe._dict(
            name="OT-001",
            company="COMPANY-B",
            logistics_plan=plan.name,
            logistics_plan_allocation="ALLOC-001",
            vehicle="VEH-001",
            docstatus=1,
            status="Completed",
        )

        with (
            patch(
                "sotrama.tp.doctype.fleet_logistics_plan.fleet_logistics_plan.frappe.get_doc",
                side_effect=[plan, task],
            ),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "must belong to the same Company and plan",
            ),
        ):
            update_logistics_plan_allocation(plan.name, task.name, "Completed")

        plan.save.assert_not_called()

    def test_task_allocation_update_completes_only_matching_submitted_task(self):
        allocation = frappe._dict(
            name="ALLOC-001",
            fleet_vehicle="VEH-001",
            operational_task=None,
            status="Planned",
        )
        plan = frappe._dict(
            name="FLP-TEST-002",
            company="COMPANY-A",
            docstatus=1,
            status="Approved",
            allocations=[allocation],
        )
        plan.save = Mock()
        task = frappe._dict(
            name="OT-001",
            company="COMPANY-A",
            logistics_plan=plan.name,
            logistics_plan_allocation=allocation.name,
            vehicle=allocation.fleet_vehicle,
            docstatus=1,
            status="Completed",
        )

        with patch(
            "sotrama.tp.doctype.fleet_logistics_plan.fleet_logistics_plan.frappe.get_doc",
            side_effect=[plan, task],
        ):
            update_logistics_plan_allocation(plan.name, task.name, "Completed")

        self.assertEqual(allocation.operational_task, task.name)
        self.assertEqual(allocation.status, "Completed")
        self.assertEqual(plan.status, "Completed")
        plan.save.assert_called_once_with(ignore_permissions=True)

    def test_plan_period_end_cannot_precede_start(self):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.period_start = "2026-12-05"
        plan.period_end = "2026-12-04"

        with self.assertRaisesRegex(
            frappe.ValidationError, "Plan Period End cannot be before Plan Period Start"
        ):
            FleetLogisticsPlan._validate_period(plan)

    def test_project_plan_requires_a_project(self):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.plan_type = "Project"

        with self.assertRaisesRegex(
            frappe.ValidationError, "Project is required when the Plan Type is Project"
        ):
            FleetLogisticsPlan._validate_period(plan)

    def test_plan_cannot_be_submitted_without_allocations(self):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.status = "Draft"

        with self.assertRaisesRegex(
            frappe.ValidationError, "Add at least one active fleet allocation"
        ):
            FleetLogisticsPlan.before_submit(plan)

    def test_plan_cannot_be_submitted_with_only_cancelled_allocations(self):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.append("allocations", {"status": "Cancelled"})

        with self.assertRaisesRegex(
            frappe.ValidationError, "Add at least one active fleet allocation"
        ):
            FleetLogisticsPlan.before_submit(plan)

    def test_approved_plan_records_approver_and_time(self):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.status = "Draft"
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-001",
                "planned_start": now_datetime(),
                "planned_end": add_to_date(now_datetime(), hours=2),
            },
        )

        with (
            patch.object(FleetLogisticsPlan, "_lock_allocation_resources"),
            patch.object(FleetLogisticsPlan, "_validate_external_allocations"),
        ):
            FleetLogisticsPlan.before_submit(plan)

        self.assertEqual(plan.status, "Approved")
        self.assertEqual(plan.approved_by, frappe.session.user)
        self.assertTrue(plan.approved_on)

    def test_overlapping_vehicle_allocations_are_rejected(self):
        start = now_datetime().replace(microsecond=0)
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.company = "COMPANY-A"
        plan.period_start = getdate(start)
        plan.period_end = getdate(add_to_date(start, days=1))
        for planned_start, planned_end in (
            (start, add_to_date(start, hours=3)),
            (add_to_date(start, hours=2), add_to_date(start, hours=4)),
        ):
            plan.append(
                "allocations",
                {
                    "fleet_vehicle": "VEH-001",
                    "planned_start": planned_start,
                    "planned_end": planned_end,
                },
            )

        with (
            patch(
                "sotrama.tp.validation.validate_submitted_vehicle",
                return_value=frappe._dict(company="COMPANY-A"),
            ),
            patch("sotrama.tp.validation.validate_active_driver"),
            patch("sotrama.tp.validation.validate_linked_document_read_permission"),
            self.assertRaisesRegex(
                frappe.ValidationError, "has overlapping allocations in this plan"
            ),
        ):
            FleetLogisticsPlan._validate_allocations(plan)

    def test_overlapping_people_are_rejected_across_roles_within_a_plan(self):
        start = now_datetime().replace(microsecond=0)
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.company = "COMPANY-A"
        plan.period_start = getdate(start)
        plan.period_end = getdate(add_to_date(start, days=1))
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-001",
                "chauffeur": "DRV-001",
                "planned_start": start,
                "planned_end": add_to_date(start, hours=3),
            },
        )
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-002",
                "equipment_operator": "DRV-001",
                "planned_start": add_to_date(start, hours=2),
                "planned_end": add_to_date(start, hours=4),
            },
        )

        with (
            patch(
                "sotrama.tp.validation.validate_submitted_vehicle",
                side_effect=lambda name, **kwargs: frappe._dict(
                    company="COMPANY-A", vehicle_status="Available"
                ),
            ),
            patch(
                "sotrama.tp.validation.validate_active_driver",
                return_value=frappe._dict(company="COMPANY-A"),
            ),
            patch("sotrama.tp.validation.validate_linked_document_read_permission"),
            self.assertRaisesRegex(
                frappe.ValidationError, "A Driver has overlapping allocations in this plan"
            ),
        ):
            FleetLogisticsPlan._validate_allocations(plan)

    def test_adjacent_vehicle_allocations_are_allowed(self):
        start = now_datetime().replace(microsecond=0)
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.company = "COMPANY-A"
        plan.period_start = getdate(start)
        plan.period_end = getdate(add_to_date(start, days=1))
        for planned_start, planned_end in (
            (start, add_to_date(start, hours=2)),
            (add_to_date(start, hours=2), add_to_date(start, hours=4)),
        ):
            plan.append(
                "allocations",
                {
                    "fleet_vehicle": "VEH-001",
                    "planned_start": planned_start,
                    "planned_end": planned_end,
                },
            )

        with (
            patch(
                "sotrama.tp.validation.validate_submitted_vehicle",
                return_value=frappe._dict(company="COMPANY-A", vehicle_status="Available"),
            ),
            patch("sotrama.tp.validation.validate_active_driver"),
            patch("sotrama.tp.validation.validate_linked_document_read_permission"),
        ):
            FleetLogisticsPlan._validate_allocations(plan)

    def test_one_person_cannot_fill_both_roles_in_one_allocation(self):
        start = now_datetime().replace(microsecond=0)
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.company = "COMPANY-A"
        plan.period_start = getdate(start)
        plan.period_end = getdate(add_to_date(start, days=1))
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-001",
                "chauffeur": "DRV-001",
                "equipment_operator": "DRV-001",
                "planned_start": start,
                "planned_end": add_to_date(start, hours=3),
            },
        )

        with (
            patch(
                "sotrama.tp.validation.validate_submitted_vehicle",
                return_value=frappe._dict(company="COMPANY-A", vehicle_status="Available"),
            ),
            patch(
                "sotrama.tp.validation.validate_active_driver",
                return_value=frappe._dict(company="COMPANY-A"),
            ),
            patch("sotrama.tp.validation.validate_linked_document_read_permission"),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "A person cannot be assigned as both chauffeur and equipment operator",
            ),
        ):
            FleetLogisticsPlan._validate_allocations(plan)

    def test_resource_locks_are_sorted_and_require_exact_company_match(self):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.company = "COMPANY-A"
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-002",
                "chauffeur": "DRV-002",
                "planned_start": now_datetime(),
                "planned_end": add_to_date(now_datetime(), hours=2),
            },
        )
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-001",
                "equipment_operator": "DRV-001",
                "planned_start": now_datetime(),
                "planned_end": add_to_date(now_datetime(), hours=2),
            },
        )
        resources = {
            "Fleet Driver": frappe._dict(company="COMPANY-A", docstatus=1, status="Active"),
            "Fleet Vehicle": frappe._dict(company="COMPANY-A", docstatus=1, vehicle_status="Available"),
        }

        def get_resource(doctype, name, fields, **kwargs):
            self.assertTrue(kwargs["for_update"])
            return resources[doctype]

        with (
            patch(
                "sotrama.tp.doctype.fleet_logistics_plan.fleet_logistics_plan.frappe.db.get_value",
                side_effect=get_resource,
            ) as get_value,
            patch("sotrama.tp.validation.validate_active_driver"),
        ):
            FleetLogisticsPlan._lock_allocation_resources(plan)

        self.assertEqual(
            [(call.args[0], call.args[1]) for call in get_value.call_args_list],
            [
                ("Fleet Driver", "DRV-001"),
                ("Fleet Driver", "DRV-002"),
                ("Fleet Vehicle", "VEH-001"),
                ("Fleet Vehicle", "VEH-002"),
            ],
        )

    def test_resource_from_another_company_is_rejected_without_identifying_it(self):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.company = "COMPANY-A"
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-OTHER",
                "planned_start": now_datetime(),
                "planned_end": add_to_date(now_datetime(), hours=2),
            },
        )

        with (
            patch(
                "sotrama.tp.doctype.fleet_logistics_plan.fleet_logistics_plan.frappe.db.get_value",
                return_value=frappe._dict(
                    company="COMPANY-B", docstatus=1, vehicle_status="Available"
                ),
            ),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "An assigned Fleet Vehicle is unavailable or does not belong to this Company",
            ),
        ):
            FleetLogisticsPlan._lock_allocation_resources(plan)

    def test_cancelled_allocations_do_not_lock_their_resources(self):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.company = "COMPANY-A"
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-CANCELLED",
                "chauffeur": "DRV-CANCELLED",
                "status": "Cancelled",
            },
        )

        with patch(
            "sotrama.tp.doctype.fleet_logistics_plan.fleet_logistics_plan.frappe.db.get_value"
        ) as get_value:
            FleetLogisticsPlan._lock_allocation_resources(plan)

        get_value.assert_not_called()

    def test_submitted_plan_allocations_cannot_overlap_another_plan(self):
        start = now_datetime().replace(microsecond=0)
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.name = "FLP-TEST-002"
        plan.company = "COMPANY-A"
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-001",
                "planned_start": start,
                "planned_end": add_to_date(start, hours=3),
            },
        )
        existing = frappe._dict(
            parent="FLP-TEST-001",
            fleet_vehicle="VEH-001",
            chauffeur=None,
            equipment_operator=None,
            planned_start=add_to_date(start, hours=1),
            planned_end=add_to_date(start, hours=4),
        )

        with (
            patch.object(
                FleetLogisticsPlan,
                "_get_submitted_allocations_for_resources",
                return_value=[existing],
            ),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "Fleet Vehicle has an overlapping allocation in another approved plan",
            ),
        ):
            plan._validate_external_allocations()

    def test_database_rejects_overlapping_submitted_plans_for_the_same_vehicle(self):
        company = _get_test_company()
        vehicle = self._create_submitted_vehicle(company)
        start = self._future_work_window()
        first = self._new_plan(company, vehicle.name, start, add_to_date(start, hours=2))
        first.submit()

        overlapping = self._new_plan(
            company,
            vehicle.name,
            add_to_date(start, hours=1),
            add_to_date(start, hours=3),
        )
        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Fleet Vehicle has an overlapping allocation in another approved plan",
        ):
            overlapping.submit()

    def test_database_allows_adjacent_submitted_vehicle_allocations(self):
        company = _get_test_company()
        vehicle = self._create_submitted_vehicle(company)
        start = self._future_work_window()
        first_end = add_to_date(start, hours=2)
        first = self._new_plan(company, vehicle.name, start, first_end)
        first.submit()

        adjacent = self._new_plan(
            company,
            vehicle.name,
            first_end,
            add_to_date(first_end, hours=2),
        )
        adjacent.submit()
        self.assertEqual(adjacent.docstatus, 1)

    def test_database_ignores_cancelled_parent_plans(self):
        company = _get_test_company()
        vehicle = self._create_submitted_vehicle(company)
        start = self._future_work_window()
        first = self._new_plan(company, vehicle.name, start, add_to_date(start, hours=2))
        first.submit()
        first.cancel()

        after_cancel = self._new_plan(
            company,
            vehicle.name,
            start,
            add_to_date(start, hours=2),
        )
        after_cancel.submit()
        self.assertEqual(after_cancel.docstatus, 1)

    def test_database_ignores_cancelled_allocation_rows(self):
        company = _get_test_company()
        vehicle = self._create_submitted_vehicle(company)
        start = self._future_work_window()
        cancelled_row_plan = frappe.new_doc("Fleet Logistics Plan")
        cancelled_row_plan.plan_title = f"Cancelled row integration {uuid.uuid4().hex[:8]}"
        cancelled_row_plan.company = company
        cancelled_row_plan.period_start = getdate(start)
        cancelled_row_plan.period_end = getdate(add_to_date(start, hours=4))
        cancelled_row_plan.plan_type = "Custom"
        cancelled_row_plan.append(
            "allocations",
            {
                "fleet_vehicle": vehicle.name,
                "planned_start": start,
                "planned_end": add_to_date(start, hours=2),
                "status": "Cancelled",
            },
        )
        cancelled_row_plan.append(
            "allocations",
            {
                "fleet_vehicle": vehicle.name,
                "planned_start": add_to_date(start, hours=2),
                "planned_end": add_to_date(start, hours=4),
            },
        )
        cancelled_row_plan.submit()

        reuse_cancelled_window = self._new_plan(
            company,
            vehicle.name,
            start,
            add_to_date(start, hours=2),
        )
        reuse_cancelled_window.submit()
        self.assertEqual(reuse_cancelled_window.docstatus, 1)

    def test_database_rejects_person_overlap_across_chauffeur_and_operator_roles(self):
        company = _get_test_company()
        chauffeur_vehicle = self._create_submitted_vehicle(company)
        operator_vehicle = self._create_submitted_vehicle(company)
        driver = self._create_submitted_driver(company)
        start = self._future_work_window()
        first = self._new_plan(
            company,
            chauffeur_vehicle.name,
            start,
            add_to_date(start, hours=2),
            chauffeur=driver.name,
        )
        first.submit()

        second = self._new_plan(
            company,
            operator_vehicle.name,
            add_to_date(start, hours=1),
            add_to_date(start, hours=3),
            operator=driver.name,
        )
        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Driver has an overlapping allocation in another approved plan",
        ):
            second.submit()

    def test_people_cannot_be_allocated_across_plans_in_different_roles(self):
        start = now_datetime().replace(microsecond=0)
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.name = "FLP-TEST-002"
        plan.company = "COMPANY-A"
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-002",
                "chauffeur": "DRV-001",
                "planned_start": start,
                "planned_end": add_to_date(start, hours=3),
            },
        )
        existing = frappe._dict(
            parent="FLP-TEST-001",
            fleet_vehicle="VEH-001",
            chauffeur=None,
            equipment_operator="DRV-001",
            planned_start=add_to_date(start, hours=1),
            planned_end=add_to_date(start, hours=4),
        )

        with (
            patch.object(
                FleetLogisticsPlan,
                "_get_submitted_allocations_for_resources",
                return_value=[existing],
            ),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "Driver has an overlapping allocation in another approved plan",
            ),
        ):
            plan._validate_external_allocations()

    def test_adjacent_vehicle_allocations_across_plans_are_allowed(self):
        start = now_datetime().replace(microsecond=0)
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.name = "FLP-TEST-002"
        plan.company = "COMPANY-A"
        plan.append(
            "allocations",
            {
                "fleet_vehicle": "VEH-001",
                "planned_start": add_to_date(start, hours=2),
                "planned_end": add_to_date(start, hours=4),
            },
        )
        existing = frappe._dict(
            parent="FLP-TEST-001",
            fleet_vehicle="VEH-001",
            chauffeur=None,
            equipment_operator=None,
            planned_start=start,
            planned_end=add_to_date(start, hours=2),
        )

        with patch.object(
            FleetLogisticsPlan,
            "_get_submitted_allocations_for_resources",
            return_value=[existing],
        ):
            plan._validate_external_allocations()

    def test_approved_plan_cannot_remove_an_allocation_linked_to_a_task(self):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.name = "FLP-TEST-002"
        plan.docstatus = 1
        previous = frappe._dict(
            allocations=[
                frappe._dict(
                    name="ALLOC-001",
                    operational_task="OT-001",
                    status="Completed",
                )
            ]
        )

        with (
            patch.object(FleetLogisticsPlan, "get_doc_before_save", return_value=previous),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "Allocations cannot be added or removed after a Fleet Logistics Plan is approved",
            ),
        ):
            FleetLogisticsPlan._validate_submitted_allocations_are_immutable(plan)

    def test_approved_plan_cannot_change_linked_allocation_status_directly(self):
        previous_row = frappe._dict(
            name="ALLOC-001",
            operational_task="OT-001",
            status="Planned",
            fleet_vehicle="VEH-001",
            planned_start="2026-12-05 08:00:00",
            planned_end="2026-12-05 12:00:00",
        )
        current_row = frappe._dict(previous_row)
        current_row.status = "Completed"
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.name = "FLP-TEST-002"
        plan.docstatus = 1
        plan.allocations = [current_row]
        previous = frappe._dict(allocations=[previous_row])

        with (
            patch.object(FleetLogisticsPlan, "get_doc_before_save", return_value=previous),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "Allocation links and statuses are managed by the Operational Task workflow",
            ),
        ):
            plan._validate_submitted_allocations_are_immutable()

    def test_operational_task_workflow_can_update_its_allocation_link_and_status(self):
        previous_row = frappe._dict(
            name="ALLOC-001",
            operational_task=None,
            status="Planned",
            fleet_vehicle="VEH-001",
            planned_start="2026-12-05 08:00:00",
            planned_end="2026-12-05 12:00:00",
        )
        current_row = frappe._dict(previous_row)
        current_row.operational_task = "OT-001"
        current_row.status = "Completed"
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.name = "FLP-TEST-002"
        plan.docstatus = 1
        plan.allocations = [current_row]
        previous = frappe._dict(allocations=[previous_row])

        with (
            patch.object(FleetLogisticsPlan, "get_doc_before_save", return_value=previous),
            patch.dict(
                frappe.flags,
                {"in_logistics_plan_allocation_update_for": plan.name},
            ),
        ):
            plan._validate_submitted_allocations_are_immutable()

    def test_approved_plan_cannot_change_linked_allocation_vehicle_or_time(self):
        previous_row = frappe._dict(
            name="ALLOC-001",
            operational_task="OT-001",
            status="Planned",
            fleet_vehicle="VEH-001",
            planned_start="2026-12-05 08:00:00",
            planned_end="2026-12-05 12:00:00",
        )
        current_row = frappe._dict(previous_row)
        current_row.fleet_vehicle = "VEH-002"
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.name = "FLP-TEST-002"
        plan.docstatus = 1
        plan.allocations = [current_row]
        previous = frappe._dict(allocations=[previous_row])

        with (
            patch.object(FleetLogisticsPlan, "get_doc_before_save", return_value=previous),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "An approved allocation cannot change its Fleet Vehicle",
            ),
        ):
            plan._validate_submitted_allocations_are_immutable()

    def test_actual_task_start_must_fall_inside_allocation_time_window(self):
        task = frappe._dict(
            status="In Progress",
            task_date="2026-12-05",
            start_date="2026-12-05 16:00:00",
            end_date=None,
        )
        allocation = frappe._dict(
            planned_start="2026-12-05 08:00:00",
            planned_end="2026-12-05 12:00:00",
        )

        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Actual Start Date must fall within the planned allocation time window",
        ):
            OperationalTask._validate_allocation_execution_window(task, allocation)

    def test_actual_task_start_at_exclusive_allocation_end_is_rejected(self):
        task = frappe._dict(
            status="In Progress",
            task_date="2026-12-05",
            start_date="2026-12-05 12:00:00",
            end_date=None,
        )
        allocation = frappe._dict(
            planned_start="2026-12-05 08:00:00",
            planned_end="2026-12-05 12:00:00",
        )

        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Actual Start Date must fall within the planned allocation time window",
        ):
            OperationalTask._validate_allocation_execution_window(task, allocation)

    def test_actual_task_end_may_equal_but_not_exceed_allocation_end(self):
        task = frappe._dict(
            status="Completed",
            task_date="2026-12-05",
            start_date="2026-12-05 08:00:00",
            end_date="2026-12-05 12:00:00",
        )
        allocation = frappe._dict(
            planned_start="2026-12-05 08:00:00",
            planned_end="2026-12-05 12:00:00",
        )
        OperationalTask._validate_allocation_execution_window(task, allocation)

        task.end_date = "2026-12-05 12:01:00"
        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Actual End Date cannot be after the planned allocation end time",
        ):
            OperationalTask._validate_allocation_execution_window(task, allocation)

    def test_completed_task_end_must_be_strictly_after_actual_start(self):
        task = frappe._dict(
            status="Completed",
            start_date="2026-12-05 08:00:00",
            end_date="2026-12-05 08:00:00",
        )

        with self.assertRaisesRegex(
            frappe.ValidationError, "End Date must be after Start Date"
        ):
            OperationalTask._validate_completion_readings(task)

    def test_plan_cannot_be_cancelled_while_operational_tasks_remain(self):
        plan = frappe.new_doc("Fleet Logistics Plan")
        plan.name = "FLP-TEST-001"

        with (
            patch(
                "sotrama.tp.doctype.fleet_logistics_plan.fleet_logistics_plan.frappe.get_all",
                return_value=[frappe._dict(name="OT-001")],
            ),
            self.assertRaisesRegex(
                frappe.ValidationError, "Cancel linked Operational Tasks"
            ),
        ):
            FleetLogisticsPlan.before_cancel(plan)

    def test_plan_allocation_lookup_returns_only_available_rows(self):
        plan = frappe._dict(
            docstatus=1,
            status="Approved",
            mission_order_reference="OM-001",
            allocations=[
                frappe._dict(
                    name="ALLOC-001",
                    status="Planned",
                    operational_task=None,
                    allocation_title="VEH-001 | 2026-12-03 08:00 - 2026-12-03 12:00",
                    fleet_vehicle="VEH-001",
                    chauffeur="DRV-001",
                    equipment_operator=None,
                    project=None,
                    origin="Site A",
                    destination="Site B",
                    service_description="Material transport",
                ),
                frappe._dict(
                    name="ALLOC-002",
                    status="Cancelled",
                    operational_task=None,
                    allocation_title="Cancelled allocation",
                ),
                frappe._dict(
                    name="ALLOC-003",
                    status="Planned",
                    operational_task="OT-002",
                    allocation_title="Already assigned",
                ),
            ],
        )

        with (
            patch(
                "sotrama.tp.doctype.operational_task.operational_task.frappe.has_permission"
            ),
            patch(
                "sotrama.tp.validation.validate_linked_document_read_permission"
            ),
            patch(
                "sotrama.tp.doctype.operational_task.operational_task.frappe.get_doc",
                return_value=plan,
            ),
            patch(
                "sotrama.tp.doctype.operational_task.operational_task.frappe.db.get_value",
                return_value=1,
            ),
        ):
            result = get_logistics_plan_allocations("FLP-TEST-001")

        self.assertEqual(result["mission_order_reference"], "OM-001")
        self.assertEqual([row["name"] for row in result["allocations"]], ["ALLOC-001"])

    def test_operational_task_rejects_orphaned_logistics_metadata_without_plan(self):
        for fieldname, value in (
            ("logistics_plan_allocation", "ALLOC-001"),
            ("logistics_allocation_title", "VEH-001 | Planned window"),
            ("logistics_visa_by", "fleet.manager@example.invalid"),
            ("logistics_visa_at", "2026-12-05 08:00:00"),
        ):
            with self.subTest(fieldname=fieldname):
                task = frappe._dict(doctype="Operational Task", logistics_plan=None)
                task[fieldname] = value
                with self.assertRaisesRegex(
                    frappe.ValidationError, "cannot be set without a Fleet Logistics Plan"
                ):
                    OperationalTask._validate_logistics_plan(task)

        task = frappe._dict(
            doctype="Operational Task",
            logistics_plan=None,
            logistics_plan_allocation=None,
            logistics_allocation_title=None,
            logistics_visa_by=None,
            logistics_visa_at=None,
        )
        OperationalTask._validate_logistics_plan(task)

        manual_reference = frappe._dict(
            doctype="Operational Task",
            logistics_plan=None,
            mission_order_reference="MANUAL-ORDER-001",
        )
        OperationalTask._validate_logistics_plan(manual_reference)

    def test_selected_plan_is_source_of_truth_for_its_mission_order_reference(self):
        planned_start = add_to_date(now_datetime(), days=1)
        planned_end = add_to_date(planned_start, hours=4)
        allocation = frappe._dict(
            name="ALLOC-001",
            fleet_vehicle="VEH-001",
            status="Planned",
            operational_task=None,
            planned_start=planned_start,
            planned_end=planned_end,
            chauffeur=None,
            equipment_operator=None,
            origin=None,
            destination=None,
            project=None,
            service_description=None,
            allocation_title="VEH-001 | 2026-12-11 08:00 - 12:00",
        )
        plan = frappe._dict(
            name="FLP-TEST-003",
            docstatus=1,
            status="Approved",
            company="COMPANY-A",
            approved_by="fleet.manager@example.invalid",
            approved_on=now_datetime(),
            mission_order_reference=None,
            allocations=[allocation],
        )
        task = frappe._dict(
            doctype="Operational Task",
            name="OT-TEST-003",
            logistics_plan=plan.name,
            logistics_plan_allocation=allocation.name,
            company="COMPANY-A",
            vehicle="VEH-001",
            task_date=getdate(planned_start),
            status="Planned",
            mission_order_reference="OLD-PLAN-ORDER",
        )

        with (
            patch("sotrama.tp.validation.validate_linked_document_read_permission"),
            patch(
                "sotrama.tp.doctype.operational_task.operational_task.frappe.get_doc",
                return_value=plan,
            ),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "Mission Order Reference must match the selected Fleet Logistics Plan",
            ),
        ):
            _call_controller_method(OperationalTask, "_validate_logistics_plan", task)

        task.mission_order_reference = None
        with (
            patch("sotrama.tp.validation.validate_linked_document_read_permission"),
            patch(
                "sotrama.tp.doctype.operational_task.operational_task.frappe.get_doc",
                return_value=plan,
            ),
        ):
            _call_controller_method(OperationalTask, "_validate_logistics_plan", task)
        self.assertIsNone(task.mission_order_reference)

    def test_material_request_link_accepts_permitted_request_from_same_company(self):
        task = frappe._dict(material_request="MAT-REQ-001", company="COMPANY-A")
        with (
            patch("sotrama.tp.validation.validate_linked_document_read_permission") as permitted,
            patch(
                "sotrama.tp.doctype.operational_task.operational_task.frappe.db.get_value",
                return_value="COMPANY-A",
            ),
        ):
            OperationalTask._validate_material_request(task)
        permitted.assert_called_once_with("Material Request", "MAT-REQ-001")

    def test_material_request_link_rejects_request_from_another_company(self):
        task = frappe._dict(material_request="MAT-REQ-002", company="COMPANY-A")
        with (
            patch("sotrama.tp.validation.validate_linked_document_read_permission"),
            patch(
                "sotrama.tp.doctype.operational_task.operational_task.frappe.db.get_value",
                return_value="COMPANY-B",
            ),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "must belong to the same Company as the task",
            ),
        ):
            OperationalTask._validate_material_request(task)

    def test_material_request_link_propagates_read_permission_denial(self):
        task = frappe._dict(material_request="MAT-REQ-003", company="COMPANY-A")
        with (
            patch(
                "sotrama.tp.validation.validate_linked_document_read_permission",
                side_effect=RuntimeError("permission denied"),
            ),
            self.assertRaisesRegex(RuntimeError, "permission denied"),
        ):
            OperationalTask._validate_material_request(task)

    def test_material_request_link_is_optional(self):
        task = frappe._dict(material_request=None, company="COMPANY-A")
        with (
            patch("sotrama.tp.validation.validate_linked_document_read_permission") as permitted,
            patch(
                "sotrama.tp.doctype.operational_task.operational_task.frappe.db.get_value"
            ) as get_value,
        ):
            OperationalTask._validate_material_request(task)
        permitted.assert_not_called()
        get_value.assert_not_called()

    def test_completed_operational_task_requires_requester_identity(self):
        task = frappe._dict(
            status="Completed",
            requester_name="",
            requester_function="",
            _validate_ready_for_submission=lambda: None,
        )
        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Requester Name and Requester Function are required",
        ):
            OperationalTask.before_submit(task)
