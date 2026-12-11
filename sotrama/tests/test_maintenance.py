import json

# Frappe integration tests for Sotrama maintenance behavior.
import uuid
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, now_datetime, today

from sotrama.tests.helpers import (
    _call_controller_method,
    _get_test_company,
    _sotrama_package_path,
)


def _create_fleet_manager_test_user():
    email = f"fleet-manager-{uuid.uuid4().hex[:8]}@example.invalid"
    user = frappe.get_doc(
        {
            "doctype": "User",
            "email": email,
            "first_name": "Fleet Manager Test",
            "user_type": "System User",
            "send_welcome_email": 0,
        }
    ).insert(ignore_permissions=True)
    user.add_roles("Fleet Manager")
    return email


class TestMaintenanceJobCard(IntegrationTestCase):
    """Test Maintenance Job Card cost calculations."""

    def setUp(self):
        """Create test dependencies."""
        self.company = _get_test_company()
        self.fleet_manager_user = _create_fleet_manager_test_user()
        self.vehicle = frappe.new_doc("Fleet Vehicle")
        self.vehicle.company = self.company
        self.vehicle.license_plate = f"TEST-MAIN-{uuid.uuid4().hex[:8].upper()}"
        self.vehicle.vehicle_category = "Truck"
        self.vehicle.insert()
        self.vehicle.submit()
        self.created_job_cards = []

        item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
        if not item_group:
            if not frappe.db.exists("Item Group", "All Item Groups"):
                frappe.get_doc(
                    {
                        "doctype": "Item Group",
                        "item_group_name": "All Item Groups",
                        "is_group": 1,
                    }
                ).insert(ignore_permissions=True)
            item_group_doc = frappe.get_doc(
                {
                    "doctype": "Item Group",
                    "item_group_name": f"Sotrama Test Parts {uuid.uuid4().hex[:6]}",
                    "parent_item_group": "All Item Groups",
                    "is_group": 0,
                }
            ).insert(ignore_permissions=True)
            item_group = item_group_doc.name

        stock_uom = frappe.db.get_value("UOM", {}, "name")
        if not stock_uom:
            stock_uom_doc = frappe.get_doc(
                {"doctype": "UOM", "uom_name": "Sotrama Test Unit"}
            ).insert(ignore_permissions=True)
            stock_uom = stock_uom_doc.name
        self.item = frappe.get_doc(
            {
                "doctype": "Item",
                "item_code": f"SOTRAMA-TEST-{uuid.uuid4().hex[:8].upper()}",
                "item_name": "Sotrama Test Spare Part",
                "item_group": item_group,
                "stock_uom": stock_uom,
                "is_stock_item": 1,
                "uoms": [{"uom": stock_uom, "conversion_factor": 1}],
            }
        ).insert(ignore_permissions=True)

    def test_automatic_schedule_lookup_uses_read_permission_and_company_scope(self):
        from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
            MaintenanceJobCard,
        )

        job_card = frappe._dict(
            job_nature="Scheduled Service",
            vehicle=self.vehicle.name,
            company=self.company,
            job_type="JT-TEST",
            maintenance_schedule=None,
        )
        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.get_list",
                return_value=[frappe._dict(name="MS-TEST", company=self.company)],
            ) as get_schedules,
            patch("frappe.has_permission", return_value=True) as has_permission,
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
        ):
            MaintenanceJobCard._validate_maintenance_schedule(job_card)

        self.assertEqual(job_card.maintenance_schedule, "MS-TEST")
        self.assertEqual(
            get_schedules.call_args.kwargs["filters"],
            {
                "vehicle": self.vehicle.name,
                "company": self.company,
                "job_type": "JT-TEST",
                "status": "Active",
                "docstatus": 1,
            },
        )
        has_permission.assert_called_once_with(
            "Fleet Maintenance Plan", "read", doc="MS-TEST", throw=True
        )
        validate_company.assert_called_once_with(self.company, "Fleet Maintenance Plan")

    def test_automatic_schedule_lookup_rejects_other_company(self):
        from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
            MaintenanceJobCard,
        )

        job_card = frappe._dict(
            job_nature="Scheduled Service",
            vehicle=self.vehicle.name,
            company=self.company,
            job_type="JT-TEST",
            maintenance_schedule=None,
        )
        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.get_list",
                return_value=[frappe._dict(name="MS-OTHER", company="OTHER-COMPANY")],
            ),
            patch("frappe.has_permission", return_value=True),
            patch("sotrama.tp.settings.validate_company_access"),
            self.assertRaises(frappe.ValidationError),
        ):
            MaintenanceJobCard._validate_maintenance_schedule(job_card)

    def _approve_return_to_service(self, job_card):
        """Exercise the actual server approval endpoint as a separate Fleet Manager."""
        from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
            approve_return_to_service,
        )

        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.get_roles",
                return_value=["Fleet Manager"],
            ),
            patch.dict(frappe.session, {"user": self.fleet_manager_user}),
            patch("frappe.model.document.Document.check_permission"),
        ):
            approve_return_to_service(job_card.name)
        job_card.reload()

    def _completed_job_card(
        self,
        functional_test_result="Satisfactory",
        include_part=False,
        functional_test_notes=None,
    ):
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.job_date = today()
        job_card.completion_date = today()
        job_card.vehicle = self.vehicle.name
        job_card.job_nature = "Repair"
        job_card.status = "Draft"
        job_card.functional_test_result = functional_test_result
        job_card.functional_test_notes = functional_test_notes
        if include_part:
            job_card.append(
                "parts_used", {"item": self.item.name, "quantity": 1}
            )
        job_card.insert(ignore_permissions=True)
        job_card.db_set(
            {
                "status": "Completed",
                "technician_signoff_by": "Administrator",
                "technician_signoff_at": now_datetime(),
            }
        )
        self.created_job_cards.append(job_card.name)
        return job_card

    def test_technician_signoff_is_recorded_when_work_is_completed(self):
        job_card = self._completed_job_card()

        self.assertEqual(job_card.technician_signoff_by, frappe.session.user)
        self.assertTrue(job_card.technician_signoff_at)
        self.assertEqual(job_card.return_to_service_status, "Pending")

    def test_job_card_cannot_be_submitted_without_return_to_service_approval(self):
        job_card = self._completed_job_card()
        job_card.flags.ignore_permissions = True

        with self.assertRaisesRegex(
            frappe.ValidationError, "A Fleet Manager must approve Return to Service"
        ):
            job_card.submit()

    def test_return_to_service_approval_requires_a_successful_functional_test(self):
        job_card = self._completed_job_card("Unsatisfactory")

        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.get_roles",
                return_value=["Fleet Manager"],
            ),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "Functional Test Result must be Satisfactory or Not Applicable",
            ),
        ):
            from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
                approve_return_to_service,
            )

            approve_return_to_service(job_card.name)

    def test_not_applicable_functional_test_requires_a_reason_for_approval(self):
        job_card = self._completed_job_card("Not Applicable")

        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.get_roles",
                return_value=["Fleet Manager"],
            ),
            patch("frappe.model.document.Document.check_permission"),
            self.assertRaisesRegex(
                frappe.ValidationError,
                "Explain why the functional test is not applicable",
            ),
        ):
            from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
                approve_return_to_service,
            )

            with patch.dict(frappe.session, {"user": self.fleet_manager_user}):
                approve_return_to_service(job_card.name)

    def test_not_applicable_functional_test_with_reason_can_be_approved(self):
        job_card = self._completed_job_card(
            "Not Applicable",
            functional_test_notes="No functional test applies to this administrative inspection.",
        )

        self._approve_return_to_service(job_card)

        self.assertEqual(job_card.return_to_service_status, "Approved")
        self.assertEqual(job_card.return_to_service_approved_by, self.fleet_manager_user)

    def test_not_applicable_without_reason_cannot_be_submitted_even_if_approval_fields_are_forged(self):
        job_card = self._completed_job_card("Not Applicable")
        job_card.db_set(
            {
                "return_to_service_status": "Approved",
                "return_to_service_approved_by": self.fleet_manager_user,
                "return_to_service_approved_at": now_datetime(),
            }
        )
        job_card.reload()

        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Explain why the functional test is not applicable",
        ):
            job_card.submit()

    def test_technician_cannot_approve_their_own_return_to_service(self):
        job_card = self._completed_job_card()

        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.get_roles",
                return_value=["Fleet Manager"],
            ),
            patch("frappe.model.document.Document.check_permission"),
            self.assertRaisesRegex(
                frappe.PermissionError,
                "different user than the technician who signed off",
            ),
        ):
            from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
                approve_return_to_service,
            )

            approve_return_to_service(job_card.name)

    def test_only_fleet_manager_or_system_manager_can_approve_return_to_service(self):
        job_card = self._completed_job_card()

        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.get_roles",
                return_value=[],
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
                approve_return_to_service,
            )

            approve_return_to_service(job_card.name)

    def test_work_changes_reopen_job_card_and_revoke_return_to_service_approval(self):
        job_card = self._completed_job_card()
        self._approve_return_to_service(job_card)
        self.assertEqual(job_card.return_to_service_status, "Approved")

        job_card.functional_test_notes = "Retest required after adjustment."
        job_card.save(ignore_permissions=True)

        self.assertEqual(job_card.status, "In Progress")
        self.assertIsNone(job_card.technician_signoff_by)
        self.assertIsNone(job_card.technician_signoff_at)
        self.assertEqual(job_card.return_to_service_status, "Pending")
        self.assertIsNone(job_card.return_to_service_approved_by)
        self.assertIsNone(job_card.return_to_service_approved_at)

    def test_submitted_return_to_service_audit_fields_are_immutable(self):
        job_card = self._completed_job_card()
        self._approve_return_to_service(job_card)
        job_card.submit()

        changes = {
            "technician_signoff_by": self.fleet_manager_user,
            "technician_signoff_at": "2000-01-01 00:00:00",
            "return_to_service_status": "Pending",
            "return_to_service_approved_by": "Administrator",
            "return_to_service_approved_at": "2000-01-01 00:00:00",
        }
        meta = frappe.get_meta("Maintenance Job Card", cached=False)
        for fieldname, value in changes.items():
            with self.subTest(fieldname=fieldname):
                self.assertFalse(meta.get_field(fieldname).allow_on_submit)
                job_card.reload()
                job_card.set(fieldname, value)
                with self.assertRaises(frappe.UpdateAfterSubmitError):
                    job_card.save(ignore_permissions=True)

    def test_unchanged_child_rows_do_not_revoke_completion_approval(self):
        job_card = self._completed_job_card(include_part=True)
        self._approve_return_to_service(job_card)

        job_card.save(ignore_permissions=True)

        self.assertEqual(job_card.status, "Completed")
        self.assertEqual(job_card.return_to_service_status, "Approved")

    def test_assignment_and_return_to_service_note_changes_reopen_completed_job_card(self):
        from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
            MaintenanceJobCard,
        )

        tracked_values = {
            "status": "Completed",
            "job_date": "2026-12-01",
            "completion_date": "2026-12-02",
            "vehicle": "VEH-001",
            "driver_at_time": "DRV-001",
            "project": "PROJECT-001",
            "cost_center": "COST-CENTER-001",
            "return_to_service_notes": "Release checked",
            "parts_used": [],
            "labour_lines": [],
            "other_costs": [],
            "photos": [],
        }
        for fieldname in ("status", "driver_at_time", "project", "cost_center", "return_to_service_notes"):
            with self.subTest(field=fieldname):
                previous = frappe._dict(tracked_values)
                current = frappe._dict(
                    {
                        **tracked_values,
                        "docstatus": 0,
                        "technician_signoff_by": "tech@example.com",
                        "technician_signoff_at": now_datetime(),
                        "return_to_service_status": "Approved",
                        "return_to_service_approved_by": "manager@example.com",
                        "return_to_service_approved_at": now_datetime(),
                    }
                )
                current[fieldname] = (
                    "In Progress" if fieldname == "status" else "CHANGED-VALUE"
                )
                current.get_doc_before_save = lambda previous=previous: previous

                MaintenanceJobCard._revalidate_completion_signoffs(current)

                self.assertEqual(current.status, "In Progress")
                self.assertIsNone(current.technician_signoff_by)
                self.assertIsNone(current.technician_signoff_at)
                self.assertEqual(current.return_to_service_status, "Pending")
                self.assertIsNone(current.return_to_service_approved_by)
                self.assertIsNone(current.return_to_service_approved_at)

    def test_job_card_cost_calculation(self):
        """Test that parts, labour, and other costs are summed correctly."""
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.vehicle = self.vehicle.name
        job_card.job_date = today()
        job_card.job_nature = "Repair"
        job_card.status = "Draft"

        # Add a part
        job_card.append(
            "parts_used",
            {
                "item": self.item.name,
                "quantity": 2,
                "rate": 500,
            },
        )

        # Add labour
        job_card.append(
            "labour_lines",
            {
                "mechanic": "Test Mechanic",
                "hours": 3,
                "rate": 1000,
            },
        )

        # Add other cost
        job_card.append(
            "other_costs",
            {
                "description": "Towing",
                "amount": 2000,
            },
        )

        # Exercise cost arithmetic independently of the Employee link validator.
        job_card._calculate_totals()

        self.assertEqual(job_card.estimated_parts_cost, 1000)
        self.assertEqual(job_card.total_parts_cost, 0)
        self.assertEqual(job_card.total_labour_cost, 3000)
        self.assertEqual(job_card.total_other_cost, 2000)
        self.assertEqual(job_card.estimated_total_cost, 6000)
        self.assertEqual(job_card.total_cost, 5000)

    def test_stock_entry_valuation_is_the_actual_parts_cost(self):
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.company = self.company
        job_card.total_labour_cost = 300
        job_card.total_other_cost = 50
        stock_entry = frappe._dict(
            name="STE-VALUATION-001",
            company=self.company,
            docstatus=1,
            total_outgoing_value=875,
        )

        with patch.object(job_card, "db_set") as db_set:
            job_card._apply_stock_entry_valuation(stock_entry)

        self.assertEqual(job_card.stock_entry, stock_entry.name)
        self.assertEqual(job_card.total_parts_cost, 875)
        self.assertEqual(job_card.total_cost, 1225)
        db_set.assert_called_once_with(
            {
                "stock_entry": stock_entry.name,
                "total_parts_cost": 875,
                "total_cost": 1225,
            }
        )

        stock_entry.docstatus = 0
        with self.assertRaises(frappe.ValidationError):
            job_card._apply_stock_entry_valuation(stock_entry)

    def test_linked_stock_entry_must_be_cancelled_through_its_job_card(self):
        from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
            validate_stock_entry_cancellation,
        )

        stock_entry = frappe._dict(name="STE-LINKED-001")
        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.db.get_value",
                return_value="JC-LINKED-001",
            ) as get_job_card,
            self.assertRaisesRegex(
                frappe.ValidationError, "Cancel Maintenance Job Card JC-LINKED-001"
            ),
        ):
            validate_stock_entry_cancellation(stock_entry)

        get_job_card.assert_called_once_with(
            "Maintenance Job Card",
            {"stock_entry": stock_entry.name, "docstatus": 1},
            "name",
        )

        with patch(
            "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.db.get_value",
            return_value=None,
        ):
            self.assertIsNone(validate_stock_entry_cancellation(stock_entry))

        # Cleanup
        # The document was never inserted; there is no database record to clean up.

    def test_job_card_labour_employee_must_belong_to_the_job_company(self):
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.company = "SOTRAMA-TEST-COMPANY"
        job_card.append(
            "labour_lines",
            {"mechanic": "EMP-TEST-001", "hours": 2, "rate": 500},
        )

        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card._validate_workshop_employee_lookup_access"
            ),
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.db.get_value",
                return_value=None,
            ) as employee_get_value,
            self.assertRaises(frappe.ValidationError),
        ):
            job_card._validate_labour_lines()
        employee_get_value.assert_called_once_with(
            "Employee",
            {"name": "EMP-TEST-001", "company": "SOTRAMA-TEST-COMPANY"},
            ["company", "employee_name"],
            as_dict=True,
        )

        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card._validate_workshop_employee_lookup_access"
            ),
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.db.get_value",
                return_value=frappe._dict(
                    company="SOTRAMA-TEST-COMPANY", employee_name="Test Mechanic"
                ),
            ),
        ):
            job_card._validate_labour_lines()
        self.assertEqual(job_card.labour_lines[0].mechanic_name, "Test Mechanic")

        job_card.labour_lines[0].mechanic = None
        job_card.labour_lines[0].mechanic_name = "Forged Employee Name"
        with patch(
            "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card._validate_workshop_employee_lookup_access"
        ) as employee_lookup:
            job_card._validate_labour_lines()
        employee_lookup.assert_not_called()
        self.assertIsNone(job_card.labour_lines[0].mechanic_name)

    def test_job_card_rejects_disabled_stock_items_server_side(self):
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.append(
            "parts_used", {"item": self.item.name, "quantity": 1, "rate": 10}
        )
        with (
            patch("sotrama.tp.validation.validate_linked_document_read_permission"),
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.db.get_value",
                return_value=frappe._dict(is_stock_item=1, disabled=1),
            ),
            self.assertRaises(frappe.ValidationError),
        ):
            job_card._validated_part_rows()

    def test_job_card_odometer_validation(self):
        """Test that Odometer After cannot be less than Odometer Before."""
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.vehicle = self.vehicle.name
        job_card.job_date = today()
        job_card.job_nature = "Repair"
        job_card.status = "Draft"
        job_card.odometer_before = 50000
        job_card.odometer_after = 40000  # Less than before
        with self.assertRaises(frappe.ValidationError):
            job_card.validate()

    def test_job_card_engine_hours_must_not_decrease(self):
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.engine_hours_before = 1250
        job_card.engine_hours_after = 1249
        with self.assertRaises(frappe.ValidationError):
            job_card._validate_engine_hours()

    def test_job_card_labour_without_costing_rate_has_no_labour_cost(self):
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.append(
            "labour_lines",
            {"mechanic": "EMP-TEST-001", "hours": 8},
        )
        job_card._calculate_totals()
        self.assertEqual(job_card.labour_lines[0].amount, 0)
        self.assertEqual(job_card.total_labour_cost, 0)

class TestFleetMaintenancePlanWorkflow(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.company = _get_test_company()
        self.fleet_manager_user = _create_fleet_manager_test_user()
        self.vehicle = frappe.new_doc("Fleet Vehicle")
        self.vehicle.company = self.company
        self.vehicle.license_plate = f"TEST-SCH-{uuid.uuid4().hex[:6]}"
        self.vehicle.vehicle_category = "Truck"
        self.vehicle.insert(ignore_permissions=True)
        self.vehicle.submit()

        self.job_type = frappe.new_doc("Maintenance Job Type")
        self.job_type.job_category = "General"
        self.job_type.job_type_name = f"Test Service {uuid.uuid4().hex[:8]}"
        self.job_type.insert(ignore_permissions=True)
        self.created_schedules = []
        self.created_job_cards = []

        self.schedule = frappe.new_doc("Fleet Maintenance Plan")
        self.schedule.vehicle = self.vehicle.name
        self.schedule.job_type = self.job_type.name
        self.schedule.schedule_type = "Calendar"
        self.schedule.interval_months = 6
        self.schedule.last_service_date = today()
        self.schedule.insert(ignore_permissions=True)
        self.schedule.submit()
        self.created_schedules.append(self.schedule.name)

    def _approve_return_to_service(self, job_card):
        """Exercise the actual server approval endpoint as a separate Fleet Manager."""
        from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
            approve_return_to_service,
        )

        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.frappe.get_roles",
                return_value=["Fleet Manager"],
            ),
            patch.dict(frappe.session, {"user": self.fleet_manager_user}),
            patch("frappe.model.document.Document.check_permission"),
        ):
            approve_return_to_service(job_card.name)
        job_card.reload()

    def test_completion_creates_one_linked_successor_and_is_idempotent(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            update_fleet_maintenance_plan_status,
        )

        self.job_type.db_set("active", 0)
        update_fleet_maintenance_plan_status(self.schedule.name, "Paused")
        update_fleet_maintenance_plan_status(self.schedule.name, "Active")
        result = update_fleet_maintenance_plan_status(self.schedule.name, "Completed")
        self.assertEqual(result["status"], "Completed")
        self.assertTrue(result["next_schedule"])
        self.created_schedules.append(result["next_schedule"])

        successor = frappe.get_doc("Fleet Maintenance Plan", result["next_schedule"])
        self.assertEqual(successor.docstatus, 1)
        self.assertEqual(successor.status, "Active")
        self.assertEqual(successor.vehicle, self.vehicle.name)
        self.assertEqual(successor.job_type, self.job_type.name)
        self.assertTrue(successor.next_due_date)

        repeated = update_fleet_maintenance_plan_status(self.schedule.name, "Completed")
        self.assertEqual(repeated["next_schedule"], successor.name)

    def test_blank_odometer_cannot_complete_a_mileage_schedule(self):
        """A reading nobody entered must not complete a schedule; an explicit 0 must.

        Frappe persists a `Float` as `NOT NULL DEFAULT 0` and casts an untouched
        value with `flt()`, so a submitted blank would reach the database as 0.0
        and look exactly like a vehicle that really is at 0 km.
        `_normalize_meter_readings` keeps such a blank as "not recorded", and
        `_was_meter_reading_cleared` is the rule both completion guards share.
        """
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            _was_meter_reading_cleared,
            update_fleet_maintenance_plan_status,
        )

        # A value nobody entered never counts as a reading.
        for blank in (None, "", "   "):
            self.assertTrue(
                _was_meter_reading_cleared(blank),
                f"{blank!r} must count as a missing reading",
            )
        # A deliberate zero and a real reading are both readings.
        for recorded in (0, 0.0, 42000, 42000.0):
            self.assertFalse(
                _was_meter_reading_cleared(recorded),
                f"{recorded!r} must count as a recorded reading",
            )

        # A submitted blank is normalized before it can be cast to 0.0, while a
        # deliberate zero survives untouched.
        blank = frappe.new_doc("Fleet Maintenance Plan")
        blank.last_service_odometer = ""
        blank._normalize_meter_readings()
        self.assertIsNone(blank.last_service_odometer)
        zero = frappe.new_doc("Fleet Maintenance Plan")
        zero.last_service_odometer = 0
        zero._normalize_meter_readings()
        self.assertEqual(zero.last_service_odometer, 0)

        # A real zero completes the schedule and rolls the due odometer forward.
        self.schedule.db_set(
            {
                "schedule_type": "Mileage",
                "interval_km": 10000,
                "last_service_odometer": 0,
            }
        )
        result = update_fleet_maintenance_plan_status(self.schedule.name, "Completed")
        self.created_schedules.append(result["next_schedule"])
        successor = frappe.get_doc("Fleet Maintenance Plan", result["next_schedule"])
        self.assertEqual(successor.last_service_odometer, 0)
        self.assertEqual(successor.next_due_odometer, 10000)

    def test_mileage_schedule_accepts_zero_odometer_and_calculates_successor(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            update_fleet_maintenance_plan_status,
        )

        self.schedule.db_set(
            {
                "schedule_type": "Mileage",
                "interval_km": 10000,
                "last_service_odometer": 0,
            }
        )
        result = update_fleet_maintenance_plan_status(self.schedule.name, "Completed")
        self.created_schedules.append(result["next_schedule"])
        successor = frappe.get_doc("Fleet Maintenance Plan", result["next_schedule"])
        self.assertEqual(successor.last_service_odometer, 0)
        self.assertEqual(successor.next_due_odometer, 10000)

    def test_mileage_schedule_rejects_negative_odometer_values(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            FleetMaintenancePlan,
        )

        for fieldname in ("last_service_odometer", "next_due_odometer"):
            with self.subTest(field=fieldname):
                schedule = frappe.new_doc("Fleet Maintenance Plan")
                schedule.schedule_type = "Mileage"
                schedule.interval_km = 1000
                schedule.set(fieldname, -1)
                with self.assertRaisesRegex(frappe.ValidationError, "cannot be negative"):
                    _call_controller_method(
                        FleetMaintenancePlan, "_validate_interval", schedule
                    )

    def test_status_endpoint_locks_schedule_before_transition_validation(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            update_fleet_maintenance_plan_status,
        )

        with patch(
            "sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan.frappe.get_doc",
            wraps=frappe.get_doc,
        ) as get_doc:
            update_fleet_maintenance_plan_status(self.schedule.name, "Active")

        matching_calls = [
            call
            for call in get_doc.call_args_list
            if call.args[:2] == ("Fleet Maintenance Plan", self.schedule.name)
        ]
        self.assertEqual(len(matching_calls), 2)
        self.assertFalse(matching_calls[0].kwargs.get("for_update", False))
        self.assertIs(matching_calls[1].kwargs.get("for_update"), True)

    def test_status_endpoint_checks_write_permission_before_locking_schedule(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            update_fleet_maintenance_plan_status,
        )

        with (
            patch(
                "sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan.frappe.get_doc",
                wraps=frappe.get_doc,
            ) as get_doc,
            patch(
                "frappe.model.document.Document.check_permission",
                side_effect=frappe.PermissionError,
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            update_fleet_maintenance_plan_status(self.schedule.name, "Paused")

        self.assertEqual(get_doc.call_count, 1)
        self.assertFalse(get_doc.call_args.kwargs.get("for_update", False))

    def test_operating_hours_schedule_creates_successor_at_next_hour_interval(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            update_fleet_maintenance_plan_status,
        )

        self.schedule.db_set(
            {
                "schedule_type": "Operating Hours",
                "interval_hours": 250,
                "last_service_engine_hours": 1250,
            }
        )
        result = update_fleet_maintenance_plan_status(self.schedule.name, "Completed")
        self.created_schedules.append(result["next_schedule"])
        successor = frappe.get_doc("Fleet Maintenance Plan", result["next_schedule"])
        self.assertEqual(successor.schedule_type, "Operating Hours")
        self.assertEqual(successor.interval_hours, 250)
        self.assertEqual(successor.last_service_engine_hours, 1250)
        self.assertEqual(successor.next_due_engine_hours, 1500)

    def test_new_schedule_rejects_inactive_maintenance_job_type(self):
        inactive_job_type = frappe.new_doc("Maintenance Job Type")
        inactive_job_type.job_category = "General"
        inactive_job_type.job_type_name = f"Inactive Service {uuid.uuid4().hex[:8]}"
        inactive_job_type.active = 0
        inactive_job_type.insert(ignore_permissions=True)

        schedule = frappe.new_doc("Fleet Maintenance Plan")
        schedule.vehicle = self.vehicle.name
        schedule.job_type = inactive_job_type.name
        schedule.schedule_type = "Calendar"
        schedule.interval_months = 6
        schedule.last_service_date = today()
        with self.assertRaises(frappe.ValidationError):
            schedule.insert(ignore_permissions=True)

    def test_job_card_allows_inactive_job_type_only_for_its_active_schedule(self):
        self.job_type.db_set("active", 0)

        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.job_type = self.job_type.name
        with self.assertRaises(frappe.ValidationError):
            job_card._validate_job_type()

        job_card.maintenance_schedule = self.schedule.name
        job_card._validate_job_type()

    def test_completed_schedule_cannot_be_cancelled_while_successor_is_active(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            update_fleet_maintenance_plan_status,
        )

        result = update_fleet_maintenance_plan_status(self.schedule.name, "Completed")
        successor_name = result["next_schedule"]
        self.created_schedules.append(successor_name)
        self.schedule.reload()

        with self.assertRaises(frappe.ValidationError):
            self.schedule.before_cancel()

        successor = frappe.get_doc("Fleet Maintenance Plan", successor_name)
        successor.cancel()
        self.schedule.reload()
        self.assertFalse(self.schedule.next_schedule)
        comments = frappe.get_all(
            "Comment",
            filters={
                "reference_doctype": "Fleet Maintenance Plan",
                "reference_name": self.schedule.name,
            },
            fields=["content"],
        )
        self.assertTrue(
            any(successor_name in (comment.content or "") for comment in comments)
        )
        self.schedule.before_cancel()

    def test_mileage_plan_completion_preserves_the_zero_odometer_reading(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            update_fleet_maintenance_plan_status,
        )

        self.schedule.db_set(
            {
                "schedule_type": "Mileage",
                "interval_km": 10000,
                "last_service_odometer": 0,
            }
        )
        result = update_fleet_maintenance_plan_status(self.schedule.name, "Completed")
        self.created_schedules.append(result["next_schedule"])
        successor = frappe.get_doc("Fleet Maintenance Plan", result["next_schedule"])
        self.assertEqual(successor.last_service_odometer, 0)
        self.assertEqual(successor.next_due_odometer, 10000)

    def test_schedule_interval_fields_are_conditionally_required_and_positive(self):
        meta = frappe.get_meta("Fleet Maintenance Plan", cached=False)
        months = meta.get_field("interval_months")
        kilometres = meta.get_field("interval_km")
        operating_hours = meta.get_field("interval_hours")

        self.assertEqual(
            months.mandatory_depends_on, "eval:doc.schedule_type == 'Calendar'"
        )
        self.assertEqual(
            kilometres.mandatory_depends_on, "eval:doc.schedule_type == 'Mileage'"
        )
        self.assertEqual(
            operating_hours.mandatory_depends_on,
            "eval:doc.schedule_type == 'Operating Hours'",
        )
        self.assertEqual(
            meta.get_field("last_service_engine_hours").mandatory_depends_on,
            "eval:doc.schedule_type == 'Operating Hours'",
        )
        self.assertTrue(meta.get_field("next_due_engine_hours").read_only)
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            FleetMaintenancePlan,
        )

        calendar_schedule = frappe._dict(
            schedule_type="Calendar", interval_months=0, interval_km=None
        )
        with self.assertRaises(frappe.ValidationError):
            _call_controller_method(
                FleetMaintenancePlan, "_validate_interval", calendar_schedule
            )
        mileage_schedule = frappe._dict(
            schedule_type="Mileage", interval_months=None, interval_km=0
        )
        with self.assertRaises(frappe.ValidationError):
            _call_controller_method(
                FleetMaintenancePlan, "_validate_interval", mileage_schedule
            )

    def test_job_card_system_managed_odometer_history_allows_only_empty_float_normalization(
        self,
    ):
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.previous_schedule_last_service_odometer = 0
        # Mirror a previously saved card whose workflow columns are still NULL;
        # only the Float history fields may be normalised on a later save.
        previous = frappe._dict(
            {
                "stock_entry": None,
                "total_parts_cost": None,
                "linked_maintenance_schedule": None,
                "previous_schedule_last_service_date": None,
                "previous_schedule_last_service_odometer": None,
                "previous_schedule_last_service_job_card": None,
                "previous_schedule_next_due_date": None,
                "previous_schedule_next_due_odometer": None,
                "applied_schedule_last_service_odometer": None,
                "previous_schedule_last_service_engine_hours": None,
                "previous_schedule_next_due_engine_hours": None,
                "applied_schedule_last_service_engine_hours": None,
                "linked_breakdown": None,
                "linked_breakdown_incident": None,
                "technician_signoff_by": None,
                "technician_signoff_at": None,
                "return_to_service_status": job_card.return_to_service_status,
                "return_to_service_approved_by": None,
                "return_to_service_approved_at": None,
            }
        )
        with patch.object(job_card, "get_doc_before_save", return_value=previous):
            job_card._validate_system_managed_fields()

        job_card.previous_schedule_last_service_odometer = 1250
        with (
            patch.object(job_card, "get_doc_before_save", return_value=previous),
            self.assertRaises(frappe.ValidationError),
        ):
            job_card._validate_system_managed_fields()

    def test_completed_scheduled_job_card_advances_same_plan_and_cancel_restores_it(
        self,
    ):
        from frappe.utils import add_months

        original_due_date = add_days(today(), 30)
        self.schedule.db_set(
            {
                "last_service_date": add_days(today(), -30),
                "next_due_date": original_due_date,
                "last_service_job_card": None,
            }
        )

        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.job_date = today()
        job_card.completion_date = today()
        job_card.vehicle = self.vehicle.name
        job_card.job_nature = "Scheduled Service"
        job_card.job_type = self.job_type.name
        job_card.maintenance_schedule = self.schedule.name
        job_card.status = "Draft"
        job_card.functional_test_result = "Not Applicable"
        job_card.functional_test_notes = (
            "Not applicable in this workflow test; it verifies schedule "
            "advancement and cancellation restoration."
        )
        job_card.insert(ignore_permissions=True)
        job_card.db_set(
            {
                "status": "Completed",
                "technician_signoff_by": "Administrator",
                "technician_signoff_at": now_datetime(),
            }
        )
        self.created_job_cards.append(job_card.name)
        self._approve_return_to_service(job_card)
        job_card.submit()

        updated_schedule = frappe.get_doc("Fleet Maintenance Plan", self.schedule.name)
        self.assertEqual(updated_schedule.status, "Active")
        self.assertEqual(updated_schedule.last_service_job_card, job_card.name)
        self.assertEqual(getdate(updated_schedule.last_service_date), getdate(today()))
        self.assertEqual(
            getdate(updated_schedule.next_due_date), getdate(add_months(today(), 6))
        )
        self.assertEqual(updated_schedule.next_schedule, None)

        job_card = frappe.get_doc("Maintenance Job Card", job_card.name)
        job_card.cancel()
        restored_schedule = frappe.get_doc("Fleet Maintenance Plan", self.schedule.name)
        self.assertIsNone(restored_schedule.last_service_job_card)
        self.assertEqual(
            getdate(restored_schedule.last_service_date),
            getdate(add_days(today(), -30)),
        )
        self.assertEqual(
            getdate(restored_schedule.next_due_date), getdate(original_due_date)
        )

    def test_scheduled_job_card_without_a_reading_keeps_the_plan_odometer(self):
        """A card that records no reading must not overwrite the plan with 0.0.

        Frappe stores a Float as NOT NULL DEFAULT 0, so `current_odometer` is
        never NULL. Falling back to it would wipe the plan's real last service
        reading (and its next due odometer) whenever a user completes a card
        without filling Odometer After, which silently suppresses the
        maintenance-due alert.
        """
        self.schedule.db_set(
            {
                "schedule_type": "Mileage",
                "interval_km": 10000,
                "last_service_date": add_days(today(), -30),
                "last_service_odometer": 42000,
                "next_due_odometer": 52000,
                "last_service_job_card": None,
            }
        )
        self.vehicle.db_set("current_odometer", 0)

        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.job_date = today()
        job_card.completion_date = today()
        job_card.vehicle = self.vehicle.name
        job_card.job_nature = "Scheduled Service"
        job_card.job_type = self.job_type.name
        job_card.maintenance_schedule = self.schedule.name
        job_card.status = "Draft"
        job_card.functional_test_result = "Not Applicable"
        job_card.functional_test_notes = (
            "Not applicable in this regression test; it verifies that a card "
            "without a meter reading leaves the plan history untouched."
        )
        job_card.insert(ignore_permissions=True)
        job_card.db_set(
            {
                "status": "Completed",
                "technician_signoff_by": "Administrator",
                "technician_signoff_at": now_datetime(),
            }
        )
        self.created_job_cards.append(job_card.name)
        self._approve_return_to_service(job_card)
        before_state = frappe.db.get_value(
            "Fleet Maintenance Plan",
            self.schedule.name,
            ["last_service_odometer", "next_due_odometer", "status", "docstatus"],
            as_dict=True,
        )
        job_card.submit()

        updated_schedule = frappe.get_doc("Fleet Maintenance Plan", self.schedule.name)
        self.fail(
            f"probe before={before_state} after={updated_schedule.last_service_odometer}/"
            f"{updated_schedule.next_due_odometer} plan={self.schedule.name} "
            f"card_schedule={job_card.maintenance_schedule} "
            f"linked={job_card.linked_maintenance_schedule} "
            f"applied={job_card.applied_schedule_last_service_odometer} "
            f"prev={job_card.previous_schedule_last_service_odometer} "
            f"after_field={job_card.odometer_after!r}"
        )

    def test_operating_hours_job_card_advances_and_restores_schedule(self):
        self.schedule.db_set(
            {
                "schedule_type": "Operating Hours",
                "interval_hours": 250,
                "last_service_engine_hours": 1000,
                "next_due_engine_hours": 1250,
                "last_service_job_card": None,
            }
        )
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.job_date = today()
        job_card.completion_date = today()
        job_card.vehicle = self.vehicle.name
        job_card.job_nature = "Scheduled Service"
        job_card.job_type = self.job_type.name
        job_card.maintenance_schedule = self.schedule.name
        job_card.status = "Draft"
        job_card.functional_test_result = "Not Applicable"
        job_card.functional_test_notes = (
            "Not applicable in this fixture; it verifies the engine-hour "
            "schedule update and restoration."
        )
        job_card.engine_hours_before = 1240
        job_card.engine_hours_after = 1250
        job_card.insert(ignore_permissions=True)
        job_card.db_set(
            {
                "status": "Completed",
                "technician_signoff_by": "Administrator",
                "technician_signoff_at": now_datetime(),
            }
        )
        self.created_job_cards.append(job_card.name)
        self._approve_return_to_service(job_card)
        job_card.submit()

        updated_schedule = frappe.get_doc("Fleet Maintenance Plan", self.schedule.name)
        self.assertEqual(updated_schedule.last_service_engine_hours, 1250)
        self.assertEqual(updated_schedule.next_due_engine_hours, 1500)
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle.name, "current_engine_hours"),
            1250,
        )

        job_card = frappe.get_doc("Maintenance Job Card", job_card.name)
        job_card.cancel()
        restored_schedule = frappe.get_doc("Fleet Maintenance Plan", self.schedule.name)
        self.assertEqual(restored_schedule.last_service_engine_hours, 1000)
        self.assertEqual(restored_schedule.next_due_engine_hours, 1250)

    def test_operating_hours_job_card_requires_an_after_reading(self):
        self.schedule.db_set(
            {
                "schedule_type": "Operating Hours",
                "interval_hours": 250,
                "last_service_engine_hours": 1000,
            }
        )
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.vehicle = self.vehicle.name
        job_card.company = self.company
        job_card.job_type = self.job_type.name
        job_card.job_nature = "Scheduled Service"
        job_card.maintenance_schedule = self.schedule.name
        with self.assertRaises(frappe.ValidationError):
            job_card._validate_maintenance_schedule()

        job_card.engine_hours_after = 1250
        job_card._validate_maintenance_schedule()

class TestMaintenanceIntegration(IntegrationTestCase):
    """Domain-focused integration coverage extracted from the former setup monolith."""

    def test_maintenance_job_card_can_select_a_specific_plan(self):
        card_meta = frappe.get_meta("Maintenance Job Card", cached=False)
        schedule_field = card_meta.get_field("maintenance_schedule")
        self.assertIsNotNone(schedule_field)
        self.assertEqual(schedule_field.fieldtype, "Link")
        self.assertEqual(schedule_field.options, "Fleet Maintenance Plan")
        schedule_meta = frappe.get_meta("Fleet Maintenance Plan", cached=False)
        last_job_card = schedule_meta.get_field("last_service_job_card")
        self.assertIsNotNone(last_job_card)
        self.assertEqual(last_job_card.options, "Maintenance Job Card")
        self.assertTrue(schedule_meta.get_field("status").read_only)
        self.assertFalse(schedule_meta.get_field("status").allow_on_submit)
        next_schedule = schedule_meta.get_field("next_schedule")
        self.assertEqual(next_schedule.fieldtype, "Link")
        self.assertEqual(next_schedule.options, "Fleet Maintenance Plan")
        self.assertTrue(next_schedule.read_only)
        self.assertFalse(next_schedule.allow_on_submit)

    def test_job_card_has_the_execution_fields_required_by_intervention_sheet(self):
        meta = frappe.get_meta("Maintenance Job Card", cached=False)
        for fieldname, fieldtype in (
            ("work_start_time", "Time"),
            ("work_end_time", "Time"),
            ("functional_test_result", "Select"),
            ("functional_test_notes", "Small Text"),
            ("engine_hours_before", "Float"),
            ("engine_hours_after", "Float"),
        ):
            self.assertEqual(meta.get_field(fieldname).fieldtype, fieldtype)
        self.assertEqual(
            meta.get_field("functional_test_result").options.splitlines()[1:],
            ["Not Performed", "Satisfactory", "Unsatisfactory", "Not Applicable"],
        )

    def test_job_card_child_tables_explain_item_and_employee_sources(self):
        card_meta = frappe.get_meta("Maintenance Job Card", cached=False)
        currency_field = card_meta.get_field("currency")
        self.assertEqual(currency_field.fieldtype, "Link")
        self.assertEqual(currency_field.fetch_from, "company.default_currency")
        self.assertTrue(currency_field.read_only)
        for fieldname in (
            "estimated_parts_cost",
            "total_parts_cost",
            "total_labour_cost",
            "total_other_cost",
            "estimated_total_cost",
            "total_cost",
        ):
            self.assertEqual(card_meta.get_field(fieldname).options, "currency")
        parts = card_meta.get_field("parts_used")
        labour = card_meta.get_field("labour_lines")
        other_costs = card_meta.get_field("other_costs")
        self.assertEqual(parts.options, "Job Card Part")
        self.assertIn("ERPNext Item", parts.description)
        self.assertIn("Optional rates are estimates only", parts.description)
        self.assertIn("Stock Entry valuation", parts.description)
        self.assertEqual(labour.options, "Job Card Labour")
        self.assertIn("Frappe HR Employee", labour.description)
        self.assertIn("Hourly rate is optional", labour.description)
        self.assertIn("additional maintenance expenses", other_costs.description)

        part_meta = frappe.get_meta("Job Card Part", cached=False)
        for fieldname in ("item", "quantity", "rate", "amount"):
            self.assertTrue(part_meta.get_field(fieldname).in_list_view, fieldname)
        self.assertFalse(part_meta.get_field("rate").reqd)
        self.assertEqual(part_meta.get_field("rate").options, "currency")
        self.assertEqual(part_meta.get_field("amount").options, "currency")
        self.assertIn("estimated unit rate only", part_meta.get_field("rate").description)
        self.assertTrue(card_meta.get_field("estimated_parts_cost").read_only)
        self.assertTrue(card_meta.get_field("estimated_total_cost").read_only)
        self.assertIn("Stock Entry", card_meta.get_field("total_parts_cost").description)
        labour_meta = frappe.get_meta("Job Card Labour", cached=False)
        self.assertFalse(labour_meta.get_field("rate").reqd)
        self.assertEqual(labour_meta.get_field("rate").options, "currency")
        self.assertEqual(labour_meta.get_field("amount").options, "currency")
        self.assertIn("Optional costing rate", labour_meta.get_field("rate").description)
        for fieldname in ("mechanic_name", "hours", "rate", "amount"):
            self.assertTrue(labour_meta.get_field(fieldname).in_list_view, fieldname)
        self.assertTrue(labour_meta.get_field("mechanic").in_list_view)
        other_cost_meta = frappe.get_meta("Job Card Other Cost", cached=False)
        self.assertEqual(other_cost_meta.get_field("amount").options, "currency")
        self.assertIn("Subcontracting", other_cost_meta.get_field("category").options)
        for fieldname in ("description", "category", "amount", "date"):
            self.assertTrue(
                other_cost_meta.get_field(fieldname).in_list_view, fieldname
            )
        for doctype in ("Breakdown Photo", "Job Card Photo"):
            photo_meta = frappe.get_meta(doctype, cached=False)
            for fieldname in ("photo", "caption", "photo_date"):
                self.assertTrue(
                    photo_meta.get_field(fieldname).in_list_view,
                    f"{doctype}.{fieldname}",
                )

        print_format = frappe.get_doc("Print Format", "Maintenance Job Card")
        self.assertTrue(print_format.print_format_builder_beta)
        print_layout = json.loads(print_format.format_data)
        print_sections = {section["label"] for section in print_layout["sections"]}
        self.assertIn("Spare Parts and Materials", print_sections)
        self.assertIn("Technicians and Labour", print_sections)
        print_fieldnames = set()

        def collect_print_fields(value):
            if isinstance(value, dict):
                if value.get("fieldname"):
                    print_fieldnames.add(value["fieldname"])
                for child in value.values():
                    collect_print_fields(child)
            elif isinstance(value, list):
                for child in value:
                    collect_print_fields(child)

        collect_print_fields(print_layout)
        self.assertIn("estimated_parts_cost", print_fieldnames)
        self.assertIn("total_parts_cost", print_fieldnames)
        self.assertIn("estimated_total_cost", print_fieldnames)
        inspection_print = frappe.get_doc("Print Format", "Vehicle Inspection Report")
        self.assertTrue(inspection_print.print_format_builder_beta)
        json.loads(inspection_print.format_data)

        self.assertEqual(labour_meta.get_field("mechanic").options, "Employee")
        self.assertEqual(labour_meta.get_field("mechanic").label, "Employee (Mechanic)")
        self.assertTrue(labour_meta.get_field("mechanic").in_list_view)
        self.assertTrue(labour_meta.get_field("mechanic_name").in_list_view)

        script = (_sotrama_package_path() / "public/js/job_card.js").read_text(
            encoding="utf-8"
        )
        for action in (
            "Add Spare Part (Item)",
            "Add Mechanic (Employee)",
            "Add Other Cost",
            "frm.set_query('mechanic', 'labour_lines'",
            "search_workshop_employees",
            "get_workshop_employee_name",
            "target_doctype: 'Maintenance Job Card'",
            "frappe.call({",
            "estimated_parts_cost: estimatedParts",
            "estimated_total_cost: estimatedParts + totalLabour + totalOther",
            "total_cost: amount(frm.doc.total_parts_cost) + totalLabour + totalOther",
            "total_labour_cost: totalLabour",
            "parts_used_remove",
            "parts_used_delete",
            "labour_lines_remove",
            "labour_lines_delete",
            "other_costs_remove",
            "other_costs_delete",
        ):
            self.assertIn(action, script)
        self.assertIn("frm.perm?.[0]?.create", script)
        self.assertIn("frm.perm?.[0]?.write", script)
        self.assertNotIn("frappe.db.get_value('Employee'", script)

        inspection_script = (
            _sotrama_package_path() / "public/js/inspection.js"
        ).read_text(encoding="utf-8")
        self.assertIn("target_doctype: 'Vehicle Inspection'", inspection_script)
        task_script = (
            _sotrama_package_path() / "public/js/operational_task.js"
        ).read_text(encoding="utf-8")
        self.assertIn("target_doctype: 'Operational Task'", task_script)

    def test_workshop_employee_lookup_is_limited_to_accessible_company_and_safe_fields(
        self,
    ):
        from sotrama.tp.doctype.maintenance_job_card.maintenance_job_card import (
            get_workshop_employee_name,
            search_workshop_employees,
        )

        module = "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card"
        with (
            patch(f"{module}.frappe.only_for") as only_for,
            patch(f"{module}.frappe.has_permission", return_value=True),
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
            patch(
                f"{module}.frappe.get_all",
                return_value=[("EMP-001", "Ali Mechanic", "Mécanicien")],
            ) as get_all,
        ):
            result = search_workshop_employees(
                "Employee",
                "Ali",
                "name",
                0,
                10,
                {"company": "SOTRAMA", "target_doctype": "Maintenance Job Card"},
            )

        self.assertEqual(result, [("EMP-001", "Ali Mechanic", "Mécanicien")])
        only_for.assert_called_once_with(
            ["System Manager", "Fleet Manager", "Workshop"]
        )
        query = get_all.call_args.kwargs
        self.assertEqual(query["fields"], ["name", "employee_name", "designation"])
        self.assertEqual(query["filters"], {"company": "SOTRAMA", "status": "Active"})
        self.assertTrue(query["as_list"])
        self.assertEqual(
            [call.args for call in validate_company.call_args_list],
            [
                ("SOTRAMA", "Maintenance Job Card"),
                ("SOTRAMA", "Employee"),
                ("SOTRAMA", "Fleet Vehicle"),
            ],
        )

        with (
            patch(f"{module}.frappe.only_for"),
            patch(f"{module}.frappe.has_permission", return_value=True),
            patch("sotrama.tp.settings.validate_company_access"),
            patch(f"{module}.frappe.db.get_value", return_value="Ali Mechanic"),
        ):
            self.assertEqual(
                get_workshop_employee_name("EMP-001", "SOTRAMA"), "Ali Mechanic"
            )

        with (
            patch(f"{module}.frappe.only_for"),
            patch(f"{module}.frappe.has_permission", return_value=True),
            patch(
                "sotrama.tp.settings.validate_company_access",
                side_effect=frappe.PermissionError,
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            get_workshop_employee_name("EMP-001", "OTHER-COMPANY")

        with (
            patch(f"{module}.frappe.only_for"),
            patch(f"{module}.frappe.has_permission", return_value=False),
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
            self.assertRaises(frappe.PermissionError),
        ):
            get_workshop_employee_name("EMP-001", "SOTRAMA")
        validate_company.assert_not_called()

        with (
            patch(f"{module}.frappe.only_for"),
            self.assertRaises(frappe.PermissionError),
        ):
            get_workshop_employee_name("EMP-001", "SOTRAMA", "TP Settings")

    def test_inspection_checklist_has_an_explicit_add_action(self):
        inspection_meta = frappe.get_meta("Vehicle Inspection", cached=False)
        checklist = inspection_meta.get_field("inspection_items")
        self.assertEqual(checklist.options, "Inspection Item")
        self.assertIn("standard checklist", checklist.description)
        self.assertTrue(inspection_meta.get_field("overall_status").read_only)

        item_meta = frappe.get_meta("Inspection Item", cached=False)
        status = item_meta.get_field("status")
        self.assertEqual(status.default, "Not Checked")
        self.assertIn("Not Checked", status.options.splitlines())
        self.assertIn("Okay", status.options.splitlines())
        self.assertIn("Defective", status.options.splitlines())
        self.assertTrue(item_meta.get_field("category").in_list_view)
        self.assertTrue(item_meta.get_field("item_details").in_list_view)
        self.assertTrue(status.in_list_view)

        script = (_sotrama_package_path() / "public/js/inspection.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("Add Custom Check", script)
        self.assertIn("new frappe.ui.Dialog", script)
        self.assertIn("status: 'Not Checked'", script)
        self.assertNotIn("is_safety_critical: 1", script)
        self.assertIn("inspection_items_add", script)
        self.assertIn("inspection_items_remove", script)
        self.assertIn("inspection_items_delete", script)
        self.assertIn("frm.perm?.[0]?.create", script)
        self.assertIn("frm.perm?.[0]?.write", script)

    def test_inspection_cannot_be_submitted_with_unchecked_items(self):
        inspection = frappe.new_doc("Vehicle Inspection")
        inspection.append(
            "inspection_items",
            {
                "category": "Freinage et direction",
                "item_details": "Brake system",
                "status": "Not Checked",
            },
        )
        inspection.validate()
        with self.assertRaises(frappe.ValidationError):
            inspection.before_submit()

        for row in inspection.inspection_items:
            row.status = "Okay"
        inspection.before_submit()

        inspection.inspection_items[0].status = "Defective"
        with self.assertRaises(frappe.ValidationError):
            inspection.before_submit()
        inspection.inspection_items[0].remarks = "Brake hose damaged"
        inspection.before_submit()

    def test_follow_up_inspection_can_be_saved_as_draft_before_checks_are_complete(
        self,
    ):
        inspection = frappe.new_doc("Vehicle Inspection")
        inspection.vehicle = "VEH-TEST-001"
        inspection.follow_up_of = "INSP-CRITICAL-001"
        inspection.append(
            "inspection_items",
            {
                "category": "Freinage et direction",
                "item_details": "Brake system",
                "status": "Not Checked",
                "is_safety_critical": 1,
            },
        )
        previous = frappe._dict(
            docstatus=1,
            has_critical_defect=1,
            vehicle="VEH-TEST-001",
            company="SOTRAMA-TEST-COMPANY",
            critical_defect_cleared_by=None,
        )
        with (
            patch(
                "sotrama.tp.validation.validate_submitted_vehicle",
                return_value=frappe._dict(company="SOTRAMA-TEST-COMPANY", docstatus=1),
            ),
            patch("frappe.has_permission", return_value=True),
            patch("sotrama.tp.settings.validate_company_access"),
            patch("frappe.get_doc", return_value=previous),
        ):
            inspection.validate()
            self.assertIsNone(inspection.overall_status)
            with self.assertRaises(frappe.ValidationError):
                inspection.before_submit()

    def test_inspection_overall_status_is_derived_from_checked_items(self):
        inspection = frappe.new_doc("Vehicle Inspection")
        inspection.append(
            "inspection_items",
            {
                "category": "Documents réglementaires",
                "item_details": "Registration documents",
                "status": "Not Checked",
                "is_safety_critical": 0,
            },
        )
        inspection._calculate_defects()
        self.assertIsNone(inspection.overall_status)

        inspection.inspection_items[0].status = "Okay"
        inspection._calculate_defects()
        self.assertEqual(inspection.overall_status, "Pass")

        inspection.inspection_items[0].status = "Defective"
        inspection.inspection_items[0].is_safety_critical = 0
        inspection.inspection_items[0].remarks = "Minor documentation defect"
        inspection._calculate_defects()
        self.assertEqual(inspection.overall_status, "Conditional Pass")

        inspection.inspection_items[0].is_safety_critical = 1
        inspection._calculate_defects()
        self.assertEqual(inspection.overall_status, "Fail")

    def test_inspection_child_records_safety_and_issue_links(self):
        meta = frappe.get_meta("Inspection Item", cached=False)
        self.assertIsNotNone(meta.get_field("is_safety_critical"))
        linked_issue = meta.get_field("linked_issue")
        self.assertIsNotNone(linked_issue)
        self.assertEqual(linked_issue.fieldtype, "Link")
        self.assertEqual(linked_issue.options, "Issue")

        inspection_meta = frappe.get_meta("Vehicle Inspection", cached=False)
        follow_up = inspection_meta.get_field("follow_up_of")
        cleared_by = inspection_meta.get_field("critical_defect_cleared_by")
        self.assertEqual(follow_up.options, "Vehicle Inspection")
        self.assertEqual(cleared_by.options, "Vehicle Inspection")
        self.assertTrue(cleared_by.read_only)
        self.assertFalse(cleared_by.allow_on_submit)

    def test_inspection_supervisor_must_be_active_and_match_company(self):
        from sotrama.tp.doctype.vehicle_inspection.vehicle_inspection import (
            VehicleInspection,
        )

        inspection = frappe.new_doc("Vehicle Inspection")
        inspection.company = "SOTRAMA-TEST-COMPANY"
        inspection.supervisor = "EMP-TEST-001"
        module = "sotrama.tp.doctype.vehicle_inspection.vehicle_inspection"
        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card._validate_workshop_employee_lookup_access"
            ) as employee_lookup,
            patch(
                f"{module}.frappe.db.get_value",
                return_value=None,
            ) as employee_get_value,
            self.assertRaises(frappe.ValidationError),
        ):
            VehicleInspection._validate_supervisor(inspection)
        employee_lookup.assert_called_once_with(
            "SOTRAMA-TEST-COMPANY", "Vehicle Inspection"
        )
        employee_get_value.assert_called_once_with(
            "Employee",
            {"name": "EMP-TEST-001", "company": "SOTRAMA-TEST-COMPANY"},
            ["company", "status"],
            as_dict=True,
        )

        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card._validate_workshop_employee_lookup_access"
            ) as employee_lookup,
            patch(
                f"{module}.frappe.db.get_value",
                return_value=frappe._dict(
                    company="SOTRAMA-TEST-COMPANY", status="Inactive"
                ),
            ),
            self.assertRaises(frappe.ValidationError),
        ):
            VehicleInspection._validate_supervisor(inspection)
        employee_lookup.assert_called_once_with(
            "SOTRAMA-TEST-COMPANY", "Vehicle Inspection"
        )

    def test_workshop_cannot_downgrade_custom_inspection_safety_checks(self):
        inspection = frappe.new_doc("Vehicle Inspection")
        row = inspection.append(
            "inspection_items",
            {
                "category": "Custom hydraulic hose",
                "status": "Not Checked",
                "is_safety_critical": 0,
            },
        )
        with (
            patch("frappe.get_roles", return_value=["Workshop"]),
            patch.object(inspection, "get_doc_before_save", return_value=None),
        ):
            inspection._enforce_safety_critical_flags()
        self.assertEqual(row.is_safety_critical, 1)

        row.is_safety_critical = 0
        row.category = "Documents réglementaires"
        previous = frappe._dict(
            inspection_items=[frappe._dict(name=row.name, is_safety_critical=1)]
        )
        with (
            patch("frappe.get_roles", return_value=["Workshop"]),
            patch.object(inspection, "get_doc_before_save", return_value=previous),
        ):
            inspection._enforce_safety_critical_flags()
        self.assertEqual(row.is_safety_critical, 1)

    def test_workshop_cannot_hide_custom_checks_in_noncritical_categories(self):
        from sotrama.tp.doctype.vehicle_inspection.vehicle_inspection import (
            STANDARD_INSPECTION_CHECKS,
        )

        inspection = frappe.new_doc("Vehicle Inspection")
        custom = inspection.append(
            "inspection_items",
            {
                "category": "Documents réglementaires",
                "item_details": "Freins défectueux à contrôler",
                "status": "Defective",
                "is_safety_critical": 0,
            },
        )
        standard = next(
            check
            for check in STANDARD_INSPECTION_CHECKS
            if not check["is_safety_critical"]
        )
        standard_row = inspection.append(
            "inspection_items", {**standard, "status": "Not Checked"}
        )
        duplicate_standard_row = inspection.append(
            "inspection_items", {**standard, "status": "Not Checked"}
        )
        with (
            patch("frappe.get_roles", return_value=["Workshop"]),
            patch.object(inspection, "get_doc_before_save", return_value=None),
        ):
            inspection._enforce_safety_critical_flags()

        self.assertEqual(custom.is_safety_critical, 1)
        self.assertEqual(standard_row.is_safety_critical, 0)
        self.assertEqual(duplicate_standard_row.is_safety_critical, 1)

    def test_inspection_server_restores_every_required_standard_check(self):
        from sotrama.tp.doctype.vehicle_inspection.vehicle_inspection import (
            STANDARD_INSPECTION_CHECKS,
        )

        inspection = frappe.new_doc("Vehicle Inspection")
        inspection.append(
            "inspection_items",
            {
                "category": "Custom check",
                "item_details": "Custom item",
                "status": "Not Checked",
            },
        )
        inspection._ensure_standard_checklist()
        categories = {row.category for row in inspection.inspection_items}
        expected = {check["category"] for check in STANDARD_INSPECTION_CHECKS}
        self.assertTrue(expected.issubset(categories))
        self.assertEqual(len(expected), 9)
        self.assertTrue(
            all(
                row.status == "Not Checked"
                for row in inspection.inspection_items
                if row.category in expected
            )
        )

    def test_negative_other_costs_are_rejected(self):
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.append("other_costs", {"description": "Credit", "amount": -100})
        with self.assertRaises(frappe.ValidationError):
            job_card._validate_other_costs()

    # The Vehicle safety-hold rule is proven through the real lifecycle in
    # TestFleetVehicleSafetyHoldLifecycle below.

    def test_critical_inspection_cannot_be_cancelled(self):
        from sotrama.tp.doctype.vehicle_inspection.vehicle_inspection import (
            VehicleInspection,
        )

        inspection = frappe.new_doc("Vehicle Inspection")
        inspection.has_critical_defect = 1
        with self.assertRaises(frappe.ValidationError):
            VehicleInspection.before_cancel(inspection)

        inspection.has_critical_defect = 0
        VehicleInspection.before_cancel(inspection)

    def test_inspection_workflow_fields_cannot_be_forged_after_submission(self):
        from sotrama.tp.doctype.vehicle_inspection.vehicle_inspection import (
            VehicleInspection,
        )

        inspection = frappe.new_doc("Vehicle Inspection")
        inspection.critical_defect_cleared_by = "INSP-FAKE"
        inspection.previous_vehicle_status = "Active"
        with (
            patch.object(
                inspection,
                "get_doc_before_save",
                return_value=frappe._dict(
                    docstatus=1,
                    critical_defect_cleared_by=None,
                    previous_vehicle_status="Out of Service",
                ),
            ),
            self.assertRaises(frappe.ValidationError),
        ):
            VehicleInspection._validate_system_managed_fields(inspection)

    def test_completed_mileage_schedule_requires_last_service_odometer(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            FleetMaintenancePlan,
        )

        schedule = frappe.new_doc("Fleet Maintenance Plan")
        schedule.schedule_type = "Mileage"
        schedule.interval_km = 10000
        schedule.status = "Completed"
        with self.assertRaises(frappe.ValidationError):
            _call_controller_method(
                FleetMaintenancePlan, "_validate_status_transition", schedule
            )

    def test_operating_hours_schedule_requires_interval_and_last_service_reading(self):
        schedule = frappe.new_doc("Fleet Maintenance Plan")
        schedule.schedule_type = "Operating Hours"
        schedule.status = "Active"
        with self.assertRaises(frappe.ValidationError):
            schedule._validate_interval()

        schedule.interval_hours = 250
        with self.assertRaises(frappe.ValidationError):
            schedule._validate_interval()

        schedule.last_service_engine_hours = 1250
        schedule._validate_interval()
        self.assertEqual(schedule.next_due_engine_hours, 1500)
        schedule.status = "Completed"
        previous = frappe._dict(docstatus=1, status="Active")
        schedule.docstatus = 1
        with patch.object(schedule, "get_doc_before_save", return_value=previous):
            schedule._validate_status_transition()

    def test_submitted_operating_hours_schedule_readings_are_system_managed(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            FleetMaintenancePlan,
        )

        schedule = frappe.new_doc("Fleet Maintenance Plan")
        schedule.schedule_type = "Operating Hours"
        schedule.interval_hours = 250
        schedule.last_service_engine_hours = 1000
        schedule._validate_interval()
        previous = frappe._dict(
            docstatus=1,
            next_schedule=None,
            last_service_job_card=None,
            last_service_engine_hours=1000,
            next_due_engine_hours=1250,
        )
        schedule.last_service_engine_hours = 1100
        with (
            patch.object(schedule, "get_doc_before_save", return_value=previous),
            self.assertRaises(frappe.ValidationError),
        ):
            _call_controller_method(
                FleetMaintenancePlan, "_validate_system_managed_fields", schedule
            )

    def test_operating_hours_schedule_keeps_meter_cache_managed_by_readings(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            FleetMaintenancePlan,
        )

        schedule = frappe.new_doc("Fleet Maintenance Plan")
        schedule.schedule_type = "Operating Hours"
        schedule.vehicle = "VEH-ENGINE-HOURS-TEST"
        schedule.last_service_engine_hours = 1250
        with (
            patch("frappe.db.get_value", return_value=1200),
            patch("frappe.db.set_value") as set_value,
            patch.object(schedule, "_create_next_occurrence") as create_next,
        ):
            FleetMaintenancePlan.on_submit(schedule)
        set_value.assert_not_called()
        create_next.assert_called_once_with()

    def test_vehicle_and_job_card_reject_negative_engine_hours(self):
        from sotrama.tp.doctype.fleet_vehicle.fleet_vehicle import (
            FleetVehicle as Vehicle,
        )

        vehicle = frappe.new_doc("Fleet Vehicle")
        vehicle.current_engine_hours = -1
        with self.assertRaises(frappe.ValidationError):
            Vehicle._validate_meter_cache(vehicle)

        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.engine_hours_after = -1
        with self.assertRaises(frappe.ValidationError):
            job_card._validate_engine_hours()

    def test_vehicle_meter_cache_is_editable_only_before_submission(self):
        from sotrama.tp.doctype.fleet_vehicle.fleet_vehicle import (
            FleetVehicle as Vehicle,
        )

        vehicle = frappe.new_doc("Fleet Vehicle")
        vehicle.current_odometer = 1200
        vehicle.current_engine_hours = 1250
        previous = frappe._dict(
            docstatus=1,
            current_odometer=1200,
            current_engine_hours=1200,
        )
        with (
            patch.object(vehicle, "get_doc_before_save", return_value=previous),
            self.assertRaises(frappe.ValidationError),
        ):
            Vehicle._validate_meter_cache(vehicle)

        field = frappe.get_meta("Fleet Vehicle", cached=False).get_field(
            "current_engine_hours"
        )
        self.assertFalse(field.read_only)
        self.assertEqual(field.read_only_depends_on, "eval:doc.docstatus == 1")
        self.assertEqual(
            frappe.get_meta("Fleet Vehicle", cached=False)
            .get_field("current_odometer")
            .read_only_depends_on,
            "eval:doc.docstatus == 1",
        )

    def test_operational_task_engine_hours_validate_local_order(self):
        from sotrama.tp.doctype.operational_task.operational_task import OperationalTask

        task = frappe.new_doc("Operational Task")
        task.vehicle = "VEH-ENGINE-HOURS-TEST"
        task.status = "Completed"
        task.start_engine_hours = 1200
        with self.assertRaises(frappe.ValidationError):
            OperationalTask._validate_engine_hours(task)

        task.end_engine_hours = 1199
        with self.assertRaises(frappe.ValidationError):
            OperationalTask._validate_engine_hours(task)

        task.end_engine_hours = 1300
        OperationalTask._validate_engine_hours(task)


class TestFleetVehicleSafetyHoldLifecycle(IntegrationTestCase):
    """Prove the Vehicle safety hold blocks real saves and cancels.

    The replaced coverage patched ``get_open_vehicle_safety_holds`` and called
    ``FleetVehicle._validate_safety_hold`` and ``FleetVehicle.before_cancel``
    directly, so a controller that stopped running the rule, or a hook Frappe
    never calls, stayed green. These tests patch nothing: a real Breakdown
    Incident and a real safety-critical Vehicle Inspection open the hold, and
    every refusal comes from a real ``save()`` or ``cancel()``.
    """

    def setUp(self):
        self.company = _get_test_company()

    def _submitted_vehicle(self):
        vehicle = frappe.get_doc(
            {
                "doctype": "Fleet Vehicle",
                "company": self.company,
                "license_plate": f"HOLD-{uuid.uuid4().hex[:9].upper()}",
            }
        )
        vehicle.current_odometer = 0
        vehicle.current_engine_hours = 0
        vehicle.insert(ignore_permissions=True)
        vehicle.submit()
        return vehicle

    def _open_breakdown(self, vehicle):
        incident = frappe.get_doc(
            {
                "doctype": "Breakdown Incident",
                "company": self.company,
                "vehicle": vehicle.name,
                "incident_date": now_datetime(),
                "description": "Hydraulic hose burst on the return line.",
            }
        )
        incident.insert(ignore_permissions=True)
        incident.submit()
        return incident

    def _open_critical_inspection(self, vehicle):
        inspection = frappe.get_doc(
            {
                "doctype": "Vehicle Inspection",
                "company": self.company,
                "vehicle": vehicle.name,
                "inspection_type": "Periodic",
                "inspection_date": getdate(now_datetime()),
            }
        )
        inspection._ensure_standard_checklist()
        for row in inspection.inspection_items:
            row.status = "Okay"
        brake_check = next(
            row
            for row in inspection.inspection_items
            if row.category == "Freinage et direction"
        )
        brake_check.item_details = "Brake system check"
        brake_check.status = "Defective"
        brake_check.remarks = "Test brake defect"
        brake_check.is_safety_critical = 1
        inspection.insert(ignore_permissions=True)
        inspection.submit()
        return inspection

    def test_a_vehicle_cannot_return_to_service_while_a_breakdown_is_open(self):
        vehicle = self._submitted_vehicle()
        self._open_breakdown(vehicle)

        reopened = frappe.get_doc("Fleet Vehicle", vehicle.name)
        self.assertEqual(reopened.vehicle_status, "Out of Service")
        reopened.vehicle_status = "Active"
        with self.assertRaises(frappe.ValidationError) as raised:
            reopened.save(ignore_permissions=True)
        self.assertIn(
            "Vehicle cannot be set to Active or In Service while an unresolved "
            "Breakdown Incident exists.",
            str(raised.exception),
        )
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", vehicle.name, "vehicle_status"),
            "Out of Service",
        )

    def test_a_vehicle_cannot_return_to_service_while_an_inspection_is_open(self):
        vehicle = self._submitted_vehicle()
        self._open_critical_inspection(vehicle)

        reopened = frappe.get_doc("Fleet Vehicle", vehicle.name)
        self.assertEqual(reopened.vehicle_status, "Out of Service")
        reopened.vehicle_status = "In Service"
        with self.assertRaises(frappe.ValidationError) as raised:
            reopened.save(ignore_permissions=True)
        self.assertIn(
            "Vehicle cannot be set to Active or In Service while an unresolved "
            "safety-critical Inspection exists.",
            str(raised.exception),
        )
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", vehicle.name, "vehicle_status"),
            "Out of Service",
        )

    def test_a_vehicle_returns_to_service_once_the_hold_is_resolved(self):
        from sotrama.tp.doctype.breakdown_incident.breakdown_incident import (
            update_breakdown_status,
        )

        vehicle = self._submitted_vehicle()
        incident = self._open_breakdown(vehicle)
        update_breakdown_status(
            incident.name,
            "Resolved",
            resolution_date=now_datetime(),
            resolution_notes="Replaced the return hose.",
        )

        reopened = frappe.get_doc("Fleet Vehicle", vehicle.name)
        self.assertEqual(reopened.vehicle_status, "Active")
        reopened.vehicle_status = "In Service"
        reopened.save(ignore_permissions=True)
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", vehicle.name, "vehicle_status"),
            "In Service",
        )

    def test_a_vehicle_with_an_open_hold_cannot_be_cancelled(self):
        vehicle = self._submitted_vehicle()
        self._open_breakdown(vehicle)

        loaded = frappe.get_doc("Fleet Vehicle", vehicle.name)
        with self.assertRaises(frappe.ValidationError) as raised:
            loaded.cancel()
        self.assertIn(
            "Resolve all open breakdowns and safety-critical inspections before "
            "cancelling this Vehicle.",
            str(raised.exception),
        )
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", vehicle.name, "docstatus"), 1
        )
