"""Equipment register for preventive maintenance (E.MNT.01)."""

import frappe
from frappe import _


def execute(filters=None):
    filters = frappe._dict(filters or {})
    conditions = [["docstatus", "=", 1]]
    if filters.get("company"):
        conditions.append(["company", "=", filters.company])

    rows = frappe.get_list(
        "Fleet Vehicle",
        fields=[
            "name",
            "license_plate",
            "vehicle_category",
            "vehicle_make",
            "model",
            "year_of_manufacture",
            "chassis_no",
            "current_location",
            "department",
            "company",
        ],
        filters=conditions,
        order_by="license_plate asc, name asc",
        limit=0,
    )
    columns = [
        {
            "label": _(label),
            "fieldname": field,
            "fieldtype": fieldtype,
            "width": width,
            **({"options": options} if options else {}),
        }
        for label, field, fieldtype, options, width in (
            ("Equipment Record ID", "name", "Link", "Fleet Vehicle", 120),
            ("Registration / Fleet Number", "license_plate", "Data", None, 145),
            ("Vehicle / Equipment Category", "vehicle_category", "Data", None, 150),
            ("Make", "vehicle_make", "Link", "Vehicle Make", 110),
            ("Model", "model", "Link", "Vehicle Model", 120),
            ("Year of Manufacture", "year_of_manufacture", "Int", None, 100),
            ("Chassis Number", "chassis_no", "Data", None, 135),
            ("Current Location", "current_location", "Data", None, 145),
            ("Department", "department", "Link", "Department", 120),
            ("Company", "company", "Link", "Company", 130),
        )
    ]
    return columns, rows
