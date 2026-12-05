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
        fields=["name", "license_plate", "vehicle_make", "model", "chassis_no", "current_location", "company"],
        filters=conditions,
        order_by="license_plate asc, name asc",
        limit=0,
    )
    columns = [
        {"label": _(label), "fieldname": field, "fieldtype": "Link" if field == "name" else "Data", "width": 120, **({"options": "Fleet Vehicle"} if field == "name" else {})}
        for label, field in (
            ("Item / Registration", "name"),
            ("Description", "license_plate"),
            ("Make", "vehicle_make"),
            ("Model", "model"),
            ("Reference / Chassis", "chassis_no"),
            ("Assignment / Location", "current_location"),
            ("Company", "company"),
        )
    ]
    return columns, rows
