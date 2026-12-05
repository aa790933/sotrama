"""Current preventive maintenance plan and meter summary (E.MNT.02)."""

import frappe
from frappe import _
from frappe.utils import now_datetime

from sotrama.tp.doctype.vehicle_meter_reading.vehicle_meter_reading import get_meter_reading_at


def execute(filters=None):
    filters = frappe._dict(filters or {})
    vehicle_filters = [["docstatus", "=", 1]]
    plan_filters = [["docstatus", "=", 1], ["status", "=", "Active"]]
    if filters.get("company"):
        vehicle_filters.append(["company", "=", filters.company])
        plan_filters.append(["company", "=", filters.company])
    if filters.get("vehicle"):
        vehicle_filters.append(["name", "=", filters.vehicle])
        plan_filters.append(["vehicle", "=", filters.vehicle])

    vehicles = frappe.get_list(
        "Fleet Vehicle",
        fields=["name", "license_plate", "vehicle_make", "model", "current_odometer", "current_engine_hours", "company"],
        filters=vehicle_filters,
        limit=0,
    )
    vehicle_map = {row.name: row for row in vehicles}
    if not vehicle_map:
        return get_columns(), []
    for vehicle in vehicle_map.values():
        for meter_type, fieldname in (("Odometer", "current_odometer"), ("Engine Hours", "current_engine_hours")):
            reading = get_meter_reading_at(vehicle.name, meter_type, now_datetime())
            if reading:
                vehicle[fieldname] = reading.reading
    plan_filters.append(["vehicle", "in", list(vehicle_map)])
    plans = frappe.get_list(
        "Fleet Maintenance Plan",
        fields=["name", "vehicle", "job_type", "schedule_type", "next_due_date", "next_due_odometer", "next_due_engine_hours", "interval_months", "interval_km", "interval_hours", "last_service_date", "last_service_odometer", "last_service_engine_hours"],
        filters=plan_filters,
        order_by="vehicle asc, next_due_date asc, name asc",
        limit=0,
    )
    return get_columns(), [
        {"vehicle": vehicle.name, "license_plate": vehicle.license_plate, "vehicle_make": vehicle.vehicle_make, "model": vehicle.model, "current_engine_hours": vehicle.current_engine_hours, "current_odometer": vehicle.current_odometer, "job_type": plan.job_type, "schedule_type": plan.schedule_type, "next_due_date": plan.next_due_date, "next_due_odometer": plan.next_due_odometer, "next_due_engine_hours": plan.next_due_engine_hours, "last_service_date": plan.last_service_date, "last_service_odometer": plan.last_service_odometer, "last_service_engine_hours": plan.last_service_engine_hours, "plan": plan.name}
        for plan in plans
        if (vehicle := vehicle_map.get(plan.vehicle))
    ]


def get_columns():
    options = {"vehicle": "Fleet Vehicle", "job_type": "Maintenance Job Type", "plan": "Fleet Maintenance Plan"}
    types = {"vehicle": "Link", "job_type": "Link", "plan": "Link", "next_due_date": "Date", "current_engine_hours": "Float", "current_odometer": "Float", "next_due_odometer": "Float", "next_due_engine_hours": "Float"}
    return [
        {"label": _(label), "fieldname": field, "fieldtype": types.get(field, "Data"), "width": 125, **({"options": options[field]} if field in options else {})}
        for label, field in (("Equipment", "vehicle"), ("Registration", "license_plate"), ("Make", "vehicle_make"), ("Model", "model"), ("Operating Hours", "current_engine_hours"), ("Kilometres Travelled", "current_odometer"), ("Service / Inspection Required", "job_type"), ("Interval Type", "schedule_type"), ("Next Due Date", "next_due_date"), ("Next Due Odometer", "next_due_odometer"), ("Next Due Engine Hours", "next_due_engine_hours"), ("Last Service Date", "last_service_date"), ("Last Service Odometer", "last_service_odometer"), ("Last Service Engine Hours", "last_service_engine_hours"), ("Maintenance Plan", "plan"))
    ]
