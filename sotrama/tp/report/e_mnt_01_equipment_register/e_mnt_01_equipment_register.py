"""Equipment register for preventive maintenance (E.MNT.01)."""

import frappe
from frappe import N_, _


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
        # N_ marks each label for extraction while _(label) translates it at
        # render time; babel never follows a variable back to this table.
        for label, field, fieldtype, options, width in (
            (N_("Equipment Record ID"), "name", "Link", "Fleet Vehicle", 120),
            (N_("Registration / Fleet Number"), "license_plate", "Data", None, 145),
            (N_("Vehicle / Equipment Category"), "vehicle_category", "Data", None, 150),
            (N_("Make"), "vehicle_make", "Link", "Vehicle Make", 110),
            (N_("Model"), "model", "Link", "Vehicle Model", 120),
            (N_("Year of Manufacture"), "year_of_manufacture", "Int", None, 100),
            (N_("Chassis Number"), "chassis_no", "Data", None, 135),
            (N_("Current Location"), "current_location", "Data", None, 145),
            (N_("Department"), "department", "Link", "Department", 120),
            (N_("Company"), "company", "Link", "Company", 130),
        )
    ]
    return columns, rows
