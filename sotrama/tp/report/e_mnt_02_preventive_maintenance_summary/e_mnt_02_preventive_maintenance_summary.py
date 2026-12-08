"""Current preventive maintenance plan and meter summary (E.MNT.02)."""

import frappe
from frappe import N_, _
from frappe.utils import flt, getdate, strip_html_tags, today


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
    plan_filters.append(["vehicle", "in", list(vehicle_map)])
    plans = frappe.get_list(
        "Fleet Maintenance Plan",
        fields=[
            "name",
            "vehicle",
            "job_type",
            "schedule_type",
            "interval_months",
            "interval_km",
            "interval_hours",
            "next_due_date",
            "next_due_odometer",
            "next_due_engine_hours",
            "last_service_date",
            "last_service_odometer",
            "last_service_engine_hours",
        ],
        filters=plan_filters,
        order_by="vehicle asc, next_due_date asc, name asc",
        limit=0,
    )
    job_type_names = sorted({plan.job_type for plan in plans if plan.job_type})
    job_types = (
        frappe.get_list(
            "Maintenance Job Type",
            fields=["name", "job_category", "description", "standard_labour_hours"],
            filters=[["name", "in", job_type_names]],
            limit=0,
        )
        if job_type_names
        else []
    )
    job_type_map = {row.name: row for row in job_types}
    return get_columns(), [
        {
            "vehicle": vehicle.name,
            "license_plate": vehicle.license_plate,
            "vehicle_make": vehicle.vehicle_make,
            "model": vehicle.model,
            "company": vehicle.company,
            "current_engine_hours": vehicle.current_engine_hours,
            "current_odometer": vehicle.current_odometer,
            "job_type": plan.job_type,
            "job_category": job_type_map.get(plan.job_type, {}).get("job_category"),
            "service_description": strip_html_tags(
                job_type_map.get(plan.job_type, {}).get("description") or ""
            ),
            "due_status": get_due_status(plan, vehicle),
            "standard_labour_hours": job_type_map.get(plan.job_type, {}).get(
                "standard_labour_hours"
            ),
            "schedule_type": plan.schedule_type,
            "interval_months": plan.interval_months,
            "interval_km": plan.interval_km,
            "interval_hours": plan.interval_hours,
            "next_due_date": plan.next_due_date,
            "next_due_odometer": plan.next_due_odometer,
            "next_due_engine_hours": plan.next_due_engine_hours,
            "last_service_date": plan.last_service_date,
            "last_service_odometer": plan.last_service_odometer,
            "last_service_engine_hours": plan.last_service_engine_hours,
            "plan": plan.name,
        }
        for plan in plans
        if (vehicle := vehicle_map.get(plan.vehicle))
    ]


def get_due_status(plan, vehicle, as_of_date=None):
    """Compare the plan's actual due threshold with today's date or current meter."""
    as_of_date = getdate(as_of_date or today())
    if plan.schedule_type == "Calendar":
        due_value = plan.next_due_date
        current_value = as_of_date
    elif plan.schedule_type == "Mileage":
        due_value = plan.next_due_odometer
        current_value = vehicle.current_odometer
    elif plan.schedule_type == "Operating Hours":
        due_value = plan.next_due_engine_hours
        current_value = vehicle.current_engine_hours
    else:
        return _("Not Set")

    if due_value in (None, ""):
        return _("Not Set")
    if current_value in (None, ""):
        return _("Meter Unavailable")

    if plan.schedule_type == "Calendar":
        due_value = getdate(due_value)
        current_value = getdate(current_value)
    else:
        due_value = flt(due_value)
        current_value = flt(current_value)
    if current_value > due_value:
        return _("Overdue")
    if current_value == due_value:
        return _("Due")
    return _("Upcoming")


def get_columns():
    options = {
        "vehicle": "Fleet Vehicle",
        "vehicle_make": "Vehicle Make",
        "model": "Vehicle Model",
        "company": "Company",
        "job_type": "Maintenance Job Type",
        "plan": "Fleet Maintenance Plan",
    }
    types = {
        "vehicle": "Link",
        "vehicle_make": "Link",
        "model": "Link",
        "company": "Link",
        "job_type": "Link",
        "plan": "Link",
        "next_due_date": "Date",
        "current_engine_hours": "Float",
        "current_odometer": "Float",
        "interval_months": "Int",
        "interval_km": "Float",
        "interval_hours": "Float",
        "standard_labour_hours": "Float",
        "next_due_odometer": "Float",
        "next_due_engine_hours": "Float",
        "last_service_date": "Date",
        "last_service_odometer": "Float",
        "last_service_engine_hours": "Float",
    }
    return [
        {
            "label": _(label),
            "fieldname": field,
            "fieldtype": types.get(field, "Data"),
            "width": width,
            **({"options": options[field]} if field in options else {}),
        }
        # N_ marks each label for extraction while _(label) translates it at
        # render time; babel never follows a variable back to this table.
        for label, field, width in (
            (N_("Equipment"), "vehicle", 120),
            (N_("Registration / Fleet Number"), "license_plate", 145),
            (N_("Make"), "vehicle_make", 110),
            (N_("Model"), "model", 120),
            (N_("Company"), "company", 130),
            (N_("Current Odometer (km)"), "current_odometer", 115),
            (N_("Current Engine Hours"), "current_engine_hours", 115),
            (N_("Service / Inspection Required"), "job_type", 165),
            (N_("Job Category"), "job_category", 110),
            (N_("Service Description"), "service_description", 200),
            (N_("Due Status"), "due_status", 105),
            (N_("Standard Labour Hours"), "standard_labour_hours", 120),
            (N_("Interval Type"), "schedule_type", 100),
            (N_("Interval Months"), "interval_months", 100),
            (N_("Interval (km)"), "interval_km", 100),
            (N_("Interval (Engine Hours)"), "interval_hours", 125),
            (N_("Next Due Date"), "next_due_date", 105),
            (N_("Next Due Odometer (km)"), "next_due_odometer", 120),
            (N_("Next Due Engine Hours"), "next_due_engine_hours", 120),
            (N_("Last Service Date"), "last_service_date", 105),
            (N_("Last Service Odometer (km)"), "last_service_odometer", 120),
            (N_("Last Service Engine Hours"), "last_service_engine_hours", 125),
            (N_("Maintenance Plan"), "plan", 150),
        )
    ]
