from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, getdate, now_datetime

from sotrama.tp.doctype.fleet_logistics_plan.fleet_logistics_plan import (
    FleetLogisticsPlan,
)
from sotrama.tp.doctype.operational_task.operational_task import (
    get_logistics_plan_allocations,
)


class TestFleetLogisticsPlan(IntegrationTestCase):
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
            frappe.ValidationError, "Add at least one fleet allocation"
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
