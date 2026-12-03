"""Seed an auditable opening snapshot for existing submitted Fleet Vehicles."""


def execute():
    import frappe
    from frappe import _

    from sotrama.tp.doctype.vehicle_meter_reading.vehicle_meter_reading import (
        record_vehicle_meter_reading,
    )

    if not frappe.db.table_exists("Vehicle Meter Reading"):
        return

    vehicles = frappe.get_all(
        "Fleet Vehicle",
        filters={"docstatus": 1},
        fields=[
            "name",
            "company",
            "current_odometer",
            "current_engine_hours",
            "modified",
        ],
        limit_page_length=0,
    )
    for vehicle in vehicles:
        for meter_type, fieldname in (
            ("Odometer", "current_odometer"),
            ("Engine Hours", "current_engine_hours"),
        ):
            reading = vehicle.get(fieldname)
            if reading in (None, "") or frappe.db.exists(
                "Vehicle Meter Reading",
                {
                    "vehicle": vehicle.name,
                    "meter_type": meter_type,
                    "docstatus": 1,
                },
            ):
                continue
            record_vehicle_meter_reading(
                vehicle=vehicle.name,
                company=vehicle.company,
                meter_type=meter_type,
                reading=reading,
                reading_datetime=vehicle.modified,
                source_type="Opening Reading",
                source_doctype="Fleet Vehicle",
                source_document=vehicle.name,
                entry_reason=_(
                    "Opening meter snapshot created during upgrade; the original reading date was unavailable."
                ),
            )
