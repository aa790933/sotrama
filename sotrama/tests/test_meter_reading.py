"""Integration tests for immutable Vehicle Meter Reading history."""

import uuid
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, get_datetime, getdate, now_datetime, today

from sotrama.tests.helpers import _get_test_company


class TestVehicleMeterReading(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.company = _get_test_company()
        self.vehicle = frappe.new_doc("Fleet Vehicle")
        self.vehicle.company = self.company
        self.vehicle.license_plate = f"TEST-METER-{uuid.uuid4().hex[:8]}"
        self.vehicle.vehicle_category = "Truck"
        self.vehicle.current_odometer = 100
        self.vehicle.current_engine_hours = 500
        self.vehicle.insert(ignore_permissions=True)
        self.vehicle.flags.ignore_permissions = True
        self.vehicle.submit()
        self.vehicle_name = self.vehicle.name
        self.created_tasks = []
        self.created_job_cards = []
        self.created_inspections = []

    def _manual_reading(self, meter_type, reading, reading_datetime=None):
        doc = frappe.new_doc("Vehicle Meter Reading")
        doc.vehicle = self.vehicle_name
        doc.meter_type = meter_type
        doc.reading = reading
        # Desk's Datetime control submits second precision, while framework
        # lifecycle timestamps can retain microseconds.
        doc.reading_datetime = reading_datetime or now_datetime().replace(microsecond=0)
        doc.entry_mode = "Manual Reading"
        doc.entry_reason = "Physical meter reading recorded during fleet verification."
        doc.insert(ignore_permissions=True)
        doc.flags.ignore_permissions = True
        doc.submit()
        return doc

    def _submit_inspection(self, inspection_date, odometer):
        inspection = frappe.new_doc("Vehicle Inspection")
        inspection.vehicle = self.vehicle_name
        inspection.inspection_type = "Periodic"
        inspection.inspection_date = inspection_date
        inspection.odometer = odometer
        inspection.insert(ignore_permissions=True)
        self.created_inspections.append(inspection.name)
        for row in inspection.inspection_items:
            row.status = "Okay"
        inspection.flags.ignore_permissions = True
        inspection.submit()
        return inspection

    def test_source_cancellation_ignores_only_meter_history_links(self):
        from sotrama import hooks as app_hooks
        from sotrama.tp.doctype.vehicle_meter_reading.vehicle_meter_reading import (
            preserve_meter_history_on_source_cancel,
        )

        expected_handler = (
            "sotrama.tp.doctype.vehicle_meter_reading.vehicle_meter_reading."
            "preserve_meter_history_on_source_cancel"
        )
        for doctype in (
            "Fleet Vehicle",
            "Operational Task",
            "Maintenance Job Card",
            "Vehicle Inspection",
        ):
            self.assertEqual(
                app_hooks.doc_events[doctype]["before_cancel"], expected_handler
            )

        source = frappe._dict(ignore_linked_doctypes=["Communication"])
        preserve_meter_history_on_source_cancel(source)
        self.assertEqual(
            source.ignore_linked_doctypes,
            ["Communication", "Vehicle Meter Reading"],
        )

    def test_vehicle_submission_creates_opening_readings_for_both_meters(self):
        readings = frappe.get_all(
            "Vehicle Meter Reading",
            filters={"vehicle": self.vehicle_name, "docstatus": 1},
            fields=["meter_type", "reading", "source_type", "source_document"],
        )
        by_type = {row.meter_type: row for row in readings}

        self.assertEqual(by_type["Odometer"].reading, 100)
        self.assertEqual(by_type["Engine Hours"].reading, 500)
        self.assertEqual(by_type["Odometer"].source_type, "Opening Reading")
        self.assertEqual(by_type["Odometer"].source_document, self.vehicle_name)

    def test_cancelling_vehicle_keeps_its_opening_meter_history(self):
        self.vehicle.cancel()
        self.assertEqual(
            frappe.db.count(
                "Vehicle Meter Reading",
                {"vehicle": self.vehicle_name, "docstatus": 1},
            ),
            2,
        )

    def test_zero_is_a_valid_opening_reading(self):
        vehicle = frappe.new_doc("Fleet Vehicle")
        vehicle.company = self.company
        vehicle.license_plate = f"TEST-ZERO-{uuid.uuid4().hex[:8]}"
        vehicle.vehicle_category = "Truck"
        vehicle.current_odometer = 0
        vehicle.current_engine_hours = 0
        vehicle.insert(ignore_permissions=True)
        vehicle.flags.ignore_permissions = True
        vehicle.submit()
        values = frappe.get_all(
            "Vehicle Meter Reading",
            filters={"vehicle": vehicle.name, "docstatus": 1},
            fields=["meter_type", "reading"],
        )
        self.assertEqual(
            {row.meter_type: row.reading for row in values},
            {"Odometer": 0, "Engine Hours": 0},
        )

    def test_upgrade_snapshot_patch_is_idempotent(self):
        from sotrama.patches.v1_5.initial_meter_readings import execute

        frappe.db.delete("Vehicle Meter Reading", {"vehicle": self.vehicle_name})
        vehicle = frappe.db.get_value(
            "Fleet Vehicle",
            self.vehicle_name,
            ["company", "current_odometer", "current_engine_hours", "modified"],
            as_dict=True,
        )
        vehicle.name = self.vehicle_name
        original_get_all = frappe.get_all

        def get_all_for_meter_patch(doctype, *args, **kwargs):
            if doctype == "Fleet Vehicle":
                return [vehicle]
            return original_get_all(doctype, *args, **kwargs)

        with patch("frappe.get_all", side_effect=get_all_for_meter_patch):
            execute()
            execute()

        readings = frappe.get_all(
            "Vehicle Meter Reading",
            filters={"vehicle": self.vehicle_name, "docstatus": 1},
            fields=["meter_type", "entry_reason"],
        )
        self.assertEqual(len(readings), 2)
        self.assertTrue(all(row.entry_reason for row in readings))

    def test_correction_form_populates_source_fields_and_allows_evidence_after_submit(self):
        meta = frappe.get_meta("Vehicle Meter Reading", cached=False)
        self.assertFalse(meta.get_field("vehicle").fetch_from)
        self.assertFalse(meta.get_field("meter_type").fetch_from)
        self.assertIn("Manual Correction", meta.get_field("vehicle").mandatory_depends_on)
        self.assertIn("Manual Correction", meta.get_field("meter_type").mandatory_depends_on)
        self.assertIn("doc.source_type != 'Manual Correction'", meta.get_field("vehicle").read_only_depends_on)
        self.assertIn("doc.source_type != 'Manual Correction'", meta.get_field("meter_type").read_only_depends_on)
        self.assertFalse(meta.get_field("reading_datetime").fetch_from)
        self.assertEqual(meta.get_field("company").fetch_from, "vehicle.company")
        self.assertTrue(meta.get_field("evidence").allow_on_submit)

        doctype_js = frappe.get_hooks("doctype_js", app_name="sotrama")
        self.assertIn("Vehicle Meter Reading", doctype_js)

    def test_manual_reading_updates_vehicle_cache_and_cannot_be_cancelled_or_edited(
        self,
    ):
        manual_datetime = add_to_date(now_datetime(), seconds=-1).replace(
            microsecond=0
        )
        opening_name = frappe.db.get_value(
            "Vehicle Meter Reading",
            {
                "vehicle": self.vehicle_name,
                "meter_type": "Odometer",
                "source_type": "Opening Reading",
            },
            "name",
        )
        # Reproduce the real precision mismatch: the opening event has a later
        # microsecond in the same displayed second as the manual Desk value.
        frappe.db.set_value(
            "Vehicle Meter Reading",
            opening_name,
            "reading_datetime",
            manual_datetime.replace(microsecond=900000),
            update_modified=False,
        )
        reading = self._manual_reading("Odometer", 150, manual_datetime)

        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_odometer"),
            150,
        )
        reading.reading = 151
        with self.assertRaises(frappe.ValidationError):
            reading.save(ignore_permissions=True)
        reading.flags.ignore_permissions = True
        with self.assertRaises(frappe.ValidationError):
            reading.cancel()
        self.assertTrue(
            frappe.get_meta("Vehicle Meter Reading", cached=False)
            .get_field("evidence")
            .allow_on_submit
        )

    def test_manual_source_type_cannot_be_selected_without_entry_mode(self):
        reading = frappe.new_doc("Vehicle Meter Reading")
        reading.vehicle = self.vehicle_name
        reading.meter_type = "Odometer"
        reading.reading = 150
        reading.reading_datetime = now_datetime()
        reading.source_type = "Manual Reading"
        reading.entry_mode = None
        reading.dont_update_if_missing = ["entry_mode"]
        reading.entry_reason = "Test server-side entry mode enforcement."

        with self.assertRaisesRegex(
            frappe.ValidationError, "Select a valid meter reading entry type"
        ):
            reading.insert(ignore_permissions=True)

    def test_reading_cannot_decrease_below_the_previous_reading(self):
        invalid = frappe.new_doc("Vehicle Meter Reading")
        invalid.vehicle = self.vehicle_name
        invalid.meter_type = "Odometer"
        invalid.reading = 90
        invalid.reading_datetime = now_datetime().replace(microsecond=0)
        invalid.entry_mode = "Manual Reading"
        invalid.entry_reason = "Backdated test reading."

        frappe.db.savepoint("invalid_meter_reading")
        try:
            invalid.insert(ignore_permissions=True)
            invalid.flags.ignore_permissions = True
            with self.assertRaises(frappe.ValidationError):
                invalid.submit()
        finally:
            frappe.db.rollback(save_point="invalid_meter_reading")

    def test_correction_cannot_exceed_the_next_reading(self):
        self._manual_reading("Odometer", 200)
        original_name = frappe.db.get_value(
            "Vehicle Meter Reading",
            {
                "vehicle": self.vehicle_name,
                "meter_type": "Odometer",
                "source_type": "Opening Reading",
            },
            "name",
        )
        correction = frappe.new_doc("Vehicle Meter Reading")
        correction.entry_mode = "Manual Correction"
        correction.correction_of = original_name
        correction.vehicle = self.vehicle_name
        correction.meter_type = "Odometer"
        correction.reading = 250
        correction.correction_reason = (
            "Test correction that would break meter chronology."
        )

        frappe.db.savepoint("invalid_meter_correction")
        try:
            correction.insert(ignore_permissions=True)
            correction.flags.ignore_permissions = True
            with self.assertRaises(frappe.ValidationError):
                correction.submit()
        finally:
            frappe.db.rollback(save_point="invalid_meter_correction")

    def test_correction_rejects_a_different_vehicle_or_meter_type(self):
        original_name = frappe.db.get_value(
            "Vehicle Meter Reading",
            {
                "vehicle": self.vehicle_name,
                "meter_type": "Odometer",
                "source_type": "Opening Reading",
            },
            "name",
        )
        correction = frappe.new_doc("Vehicle Meter Reading")
        correction.entry_mode = "Manual Correction"
        correction.correction_of = original_name
        correction.vehicle = self.vehicle_name
        correction.meter_type = "Engine Hours"
        correction.reading = 550
        correction.correction_reason = "Attempt to select a different meter type."

        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Only an active reading for the same Vehicle and meter can be corrected",
        ):
            correction.insert(ignore_permissions=True)

    def test_correction_supersedes_original_without_deleting_history(self):
        later = self._manual_reading("Odometer", 200)
        original = frappe.get_doc(
            "Vehicle Meter Reading",
            frappe.db.get_value(
                "Vehicle Meter Reading",
                {
                    "vehicle": self.vehicle_name,
                    "meter_type": "Odometer",
                    "source_type": "Opening Reading",
                },
                "name",
            ),
        )
        correction = frappe.new_doc("Vehicle Meter Reading")
        correction.entry_mode = "Manual Correction"
        correction.correction_of = original.name
        correction.vehicle = self.vehicle_name
        correction.meter_type = "Odometer"
        correction.reading = 150
        correction.correction_reason = "The original value was transcribed incorrectly."
        correction.reading_datetime = None
        correction.insert(ignore_permissions=True)
        correction.flags.ignore_permissions = True
        correction.submit()

        original.reload()
        correction.reload()
        self.assertEqual(original.docstatus, 1)
        self.assertEqual(original.superseded_by, correction.name)
        self.assertEqual(correction.docstatus, 1)
        self.assertEqual(correction.reading_datetime, original.reading_datetime)
        self.assertEqual(correction.event_order, original.event_order)
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_odometer"),
            later.reading,
        )

        duplicate_correction = frappe.new_doc("Vehicle Meter Reading")
        duplicate_correction.entry_mode = "Manual Correction"
        duplicate_correction.correction_of = original.name
        duplicate_correction.vehicle = self.vehicle_name
        duplicate_correction.meter_type = "Odometer"
        duplicate_correction.reading = 160
        duplicate_correction.correction_reason = "Attempt to correct a superseded reading."
        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Only an active reading for the same Vehicle and meter can be corrected",
        ):
            duplicate_correction.insert(ignore_permissions=True)

    def test_correction_can_adjust_timestamp_without_breaking_sequence(self):
        later = self._manual_reading("Odometer", 200)
        original_name = frappe.db.get_value(
            "Vehicle Meter Reading",
            {
                "vehicle": self.vehicle_name,
                "meter_type": "Odometer",
                "source_type": "Opening Reading",
            },
            "name",
        )
        original_date = add_to_date(now_datetime(), days=-1)
        frappe.db.set_value(
            "Vehicle Meter Reading",
            original_name,
            "reading_datetime",
            original_date,
            update_modified=False,
        )

        correction = frappe.new_doc("Vehicle Meter Reading")
        correction.entry_mode = "Manual Correction"
        correction.correction_of = original_name
        correction.vehicle = self.vehicle_name
        correction.meter_type = "Odometer"
        correction.reading = 150
        correction.correction_reason = (
            "The original reading timestamp was entered incorrectly."
        )
        corrected_datetime = add_to_date(later.reading_datetime, minutes=-1)
        correction.reading_datetime = corrected_datetime
        correction.insert(ignore_permissions=True)
        correction.flags.ignore_permissions = True
        correction.submit()

        correction.reload()
        self.assertEqual(correction.reading_datetime, corrected_datetime)
        self.assertEqual(
            correction.event_order,
            frappe.db.get_value("Vehicle Meter Reading", original_name, "event_order"),
        )
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_odometer"),
            later.reading,
        )

    def test_operational_task_records_both_meters_and_cancellation_keeps_history(self):
        from sotrama.tp.doctype.vehicle_meter_reading.vehicle_meter_reading import (
            record_vehicle_meter_reading,
        )

        # The opening snapshot predates this operation; avoid same-second ordering
        # ambiguity between the Vehicle submission and the task's end timestamp.
        frappe.db.set_value(
            "Vehicle Meter Reading",
            {
                "vehicle": self.vehicle_name,
                "source_type": "Opening Reading",
            },
            "reading_datetime",
            add_to_date(now_datetime(), days=-1),
            update_modified=False,
        )

        task_start = add_to_date(now_datetime(), hours=-1).replace(microsecond=0)

        task = frappe.new_doc("Operational Task")
        task.task_date = today()
        task.vehicle = self.vehicle_name
        task.company = self.company
        task.task_type = "Earthmoving"
        task.status = "Planned"
        task.service_performed = "Completed the assigned earthmoving work."
        task.requester_name = "Test Requester"
        task.requester_function = "Site Supervisor"
        task.logistics_operation_type = "Handling"
        task.service_done = "Yes"
        task.start_date = task_start
        task.end_date = now_datetime().replace(microsecond=0)
        task.end_odometer = 110
        task.end_engine_hours = 510
        task.insert(ignore_permissions=True)
        self.created_tasks.append(task.name)
        # Frappe 16.63.0 validates system-managed meter fields during insert();
        # set them after insert via db_set, matching ERPNext test patterns.
        task.db_set(
            {
                "status": "In Progress",
                "start_odometer": 100,
                "start_engine_hours": 500,
            }
        )
        task.db_set(
            {
                "status": "Completed",
                "start_odometer": 100,
                "start_engine_hours": 500,
            }
        )
        task.flags.ignore_permissions = True
        task.submit()

        source_readings = frappe.get_all(
            "Vehicle Meter Reading",
            filters={
                "source_doctype": "Operational Task",
                "source_document": task.name,
            },
            fields=["name", "meter_type", "reading", "reading_datetime"],
        )
        self.assertEqual(
            {row.meter_type for row in source_readings}, {"Odometer", "Engine Hours"}
        )
        self.assertEqual(task.start_odometer, 100)
        self.assertEqual(task.start_engine_hours, 500)
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_odometer"),
            110,
        )
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_engine_hours"),
            510,
        )

        repeated = record_vehicle_meter_reading(
            vehicle=self.vehicle_name,
            company=self.company,
            meter_type="Odometer",
            reading=110,
            reading_datetime=task.end_date,
            source_type="Operational Task",
            source_doctype="Operational Task",
            source_document=task.name,
        )
        self.assertEqual(
            len([row for row in source_readings if row.meter_type == "Odometer"]), 1
        )
        self.assertEqual(
            repeated.name,
            next(row.name for row in source_readings if row.meter_type == "Odometer"),
        )

        task.flags.ignore_permissions = True
        task.cancel()
        self.assertTrue(
            frappe.db.exists(
                "Vehicle Meter Reading",
                {"source_doctype": "Operational Task", "source_document": task.name},
            )
        )
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_odometer"),
            110,
        )
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_engine_hours"),
            510,
        )

    def test_operational_task_requires_completion_before_submission(self):
        task = frappe.new_doc("Operational Task")
        task.status = "Planned"
        with self.assertRaisesRegex(
            frappe.ValidationError, "Only completed Operational Tasks can be submitted"
        ):
            task._validate_ready_for_submission()

        task.status = "In Progress"
        with self.assertRaises(frappe.ValidationError):
            task._validate_ready_for_submission()

        task.status = "Completed"
        task._validate_ready_for_submission()

    def test_operational_task_meter_fields_are_server_managed(self):
        meta = frappe.get_meta("Operational Task", cached=False)
        self.assertTrue(meta.get_field("start_odometer").read_only)
        self.assertTrue(meta.get_field("start_engine_hours").read_only)
        self.assertIn("doc.status == 'In Progress'", meta.get_field("start_date").mandatory_depends_on)
        self.assertIn("doc.status == 'Completed'", meta.get_field("end_date").mandatory_depends_on)
        self.assertIn("doc.start_odometer != null", meta.get_field("end_odometer").mandatory_depends_on)
        self.assertIn("doc.start_engine_hours != null", meta.get_field("end_engine_hours").mandatory_depends_on)

    def test_operational_task_start_meters_come_from_approved_history(self):
        from sotrama.tp.doctype.operational_task.operational_task import OperationalTask
        from sotrama.tp.doctype.vehicle_meter_reading.vehicle_meter_reading import (
            get_meter_reading_at,
        )

        start_datetime = add_to_date(now_datetime(), hours=-1).replace(microsecond=0)
        frappe.db.set_value(
            "Vehicle Meter Reading",
            {"vehicle": self.vehicle_name, "source_type": "Opening Reading"},
            "reading_datetime",
            add_to_date(start_datetime, days=-1),
            update_modified=False,
        )

        task = frappe.new_doc("Operational Task")
        task.vehicle = self.vehicle_name
        task.status = "In Progress"
        task.start_date = start_datetime
        OperationalTask._populate_start_meter_readings(task)

        self.assertEqual(task.start_odometer, 100)
        self.assertEqual(task.start_engine_hours, 500)
        self.assertEqual(
            get_meter_reading_at(self.vehicle_name, "Odometer", start_datetime).reading,
            100,
        )

        task.status = "Completed"
        task.end_date = add_to_date(start_datetime, hours=1)
        task.end_odometer = 110
        task.end_engine_hours = 510
        OperationalTask._populate_start_meter_readings(task)
        OperationalTask._validate_completion_readings(task)

        task.end_odometer = 99
        with self.assertRaisesRegex(frappe.ValidationError, "cannot be less"):
            OperationalTask._validate_completion_readings(task)

        task.end_odometer = 110
        task.end_engine_hours = None
        with self.assertRaisesRegex(frappe.ValidationError, "End Engine Hours is required"):
            OperationalTask._validate_completion_readings(task)

    def test_tracked_meter_requires_a_baseline_at_or_before_task_start(self):
        from sotrama.tp.doctype.operational_task.operational_task import OperationalTask

        task = frappe.new_doc("Operational Task")
        task.vehicle = self.vehicle_name
        task.status = "In Progress"
        task.start_date = add_to_date(now_datetime(), days=-1)

        with self.assertRaisesRegex(
            frappe.ValidationError,
            "No approved Odometer reading exists at or before the task start",
        ):
            OperationalTask._populate_start_meter_readings(task)

    def test_maintenance_job_card_records_both_meters_and_keeps_them_after_cancel(self):
        job_card = frappe.new_doc("Maintenance Job Card")
        job_card.job_date = today()
        job_card.completion_date = today()
        job_card.vehicle = self.vehicle_name
        job_card.job_nature = "Repair"
        job_card.status = "Draft"
        job_card.functional_test_result = "Satisfactory"
        job_card.odometer_after = 120
        job_card.engine_hours_after = 520
        job_card.insert(ignore_permissions=True)
        job_card.db_set(
            {
                "status": "Completed",
                "technician_signoff_by": "Administrator",
                "technician_signoff_at": now_datetime(),
            }
        )
        self.created_job_cards.append(job_card.name)
        job_card.db_set(
            {
                "return_to_service_status": "Approved",
                "return_to_service_approved_by": "Administrator",
                "return_to_service_approved_at": now_datetime(),
            }
        )
        job_card.reload()
        job_card.flags.ignore_permissions = True
        job_card.submit()

        readings = frappe.get_all(
            "Vehicle Meter Reading",
            filters={
                "source_doctype": "Maintenance Job Card",
                "source_document": job_card.name,
                "docstatus": 1,
            },
            fields=["meter_type", "reading"],
        )
        self.assertEqual(
            {row.meter_type: row.reading for row in readings},
            {"Odometer": 120, "Engine Hours": 520},
        )

        job_card.cancel()
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_odometer"),
            120,
        )
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_engine_hours"),
            520,
        )
        self.assertEqual(
            frappe.db.count(
                "Vehicle Meter Reading",
                {
                    "source_doctype": "Maintenance Job Card",
                    "source_document": job_card.name,
                    "docstatus": 1,
                },
            ),
            2,
        )

    def test_vehicle_inspection_records_odometer_at_submission_time_for_today(self):
        started_at = now_datetime()
        inspection = self._submit_inspection(today(), 130)
        finished_at = now_datetime()

        reading = frappe.db.get_value(
            "Vehicle Meter Reading",
            {
                "source_doctype": "Vehicle Inspection",
                "source_document": inspection.name,
                "meter_type": "Odometer",
                "docstatus": 1,
            },
            ["name", "reading", "reading_datetime", "source_type"],
            as_dict=True,
        )
        inspection.reload()
        inspection._record_vehicle_meter_reading()
        reading_count = frappe.db.count(
            "Vehicle Meter Reading",
            {
                "source_doctype": "Vehicle Inspection",
                "source_document": inspection.name,
                "meter_type": "Odometer",
                "docstatus": 1,
            },
        )
        self.assertIsNotNone(reading)
        self.assertEqual(reading.reading, 130)
        self.assertEqual(reading.source_type, "Vehicle Inspection")
        self.assertGreaterEqual(reading.reading_datetime, started_at)
        self.assertLessEqual(reading.reading_datetime, finished_at)
        self.assertEqual(reading_count, 1)
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_odometer"),
            130,
        )

    def test_today_inspection_uses_current_time_not_the_document_modified_timestamp(self):
        from sotrama.tp.doctype.vehicle_inspection.vehicle_inspection import (
            VehicleInspection,
        )

        fixed_now = now_datetime().replace(microsecond=123456)
        inspection = VehicleInspection(
            {
                "doctype": "Vehicle Inspection",
                "vehicle": self.vehicle_name,
                "company": self.company,
                "inspection_date": today(),
                "odometer": 130,
                "modified": fixed_now - timedelta(days=1),
            }
        )
        with (
            patch(
                "sotrama.tp.doctype.vehicle_inspection.vehicle_inspection.now_datetime",
                return_value=fixed_now,
            ),
            patch(
                "sotrama.tp.doctype.vehicle_meter_reading.vehicle_meter_reading.record_vehicle_meter_reading"
            ) as record_reading,
        ):
            inspection._record_vehicle_meter_reading()

        self.assertEqual(record_reading.call_args.kwargs["reading_datetime"], fixed_now)

    def test_vehicle_inspection_rejects_a_future_inspection_date_without_a_meter_reading(self):
        future_date = getdate(today()) + timedelta(days=1)
        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Inspection Date cannot be in the future",
        ):
            self._submit_inspection(future_date, None)

    def test_past_vehicle_inspection_uses_end_of_day_as_reading_time(self):
        opening_name = frappe.db.get_value(
            "Vehicle Meter Reading",
            {
                "vehicle": self.vehicle_name,
                "meter_type": "Odometer",
                "source_type": "Opening Reading",
            },
            "name",
        )
        frappe.db.set_value(
            "Vehicle Meter Reading",
            opening_name,
            "reading_datetime",
            add_to_date(now_datetime(), days=-2),
            update_modified=False,
        )
        past_date = getdate(today()) - timedelta(days=1)
        inspection = self._submit_inspection(past_date, 130)
        reading = frappe.db.get_value(
            "Vehicle Meter Reading",
            {
                "source_doctype": "Vehicle Inspection",
                "source_document": inspection.name,
                "meter_type": "Odometer",
                "docstatus": 1,
            },
            ["name", "reading_datetime"],
            as_dict=True,
        )
        self.assertEqual(
            reading.reading_datetime,
            get_datetime(f"{past_date} 23:59:59"),
        )

        inspection.cancel()
        self.assertTrue(frappe.db.exists("Vehicle Meter Reading", reading.name))
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", self.vehicle_name, "current_odometer"),
            130,
        )

    def test_manual_reading_company_is_fetched_from_vehicle(self):
        reading = frappe.new_doc("Vehicle Meter Reading")
        reading.vehicle = self.vehicle_name
        reading.meter_type = "Odometer"
        reading.reading = 120
        reading.reading_datetime = now_datetime()
        reading.entry_mode = "Manual Reading"
        reading.entry_reason = "Test company validation."
        reading.insert(ignore_permissions=True)
        self.assertEqual(reading.vehicle, self.vehicle_name)
        self.assertEqual(reading.company, self.company)

    def test_manual_reading_rejects_a_mismatched_company(self):
        reading = frappe.new_doc("Vehicle Meter Reading")
        reading.vehicle = self.vehicle_name
        reading.company = "__SOTRAMA_MISMATCHED_COMPANY__"
        reading.meter_type = "Odometer"
        reading.reading = 120
        reading.reading_datetime = now_datetime()
        reading.entry_mode = "Manual Reading"
        reading.entry_reason = "Test company ownership validation."

        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Meter reading Company must match its Vehicle Company",
        ):
            reading._set_source_and_company()
