"""Fleet cost analysis by vehicle, using submitted ERPNext fleet transactions.

Actual stock valuation and costed labour come from submitted Maintenance Job Cards and distance comes
from submitted Operational Tasks. Depreciation is a transparent straight-line
estimate for the selected period; it is not a replacement for ERPNext Asset
depreciation or ledger balances.
"""

import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate, today


def execute(filters=None):
    filters = frappe._dict(filters or {})
    validate_filters(filters)
    return get_columns(), get_data(filters)


def validate_filters(filters):
    if (
        filters.get("from_date")
        and filters.get("to_date")
        and getdate(filters.from_date) > getdate(filters.to_date)
    ):
        frappe.throw(_("From Date cannot be after To Date."))


def get_columns():
    return [
        {
            "label": _("Fleet Vehicle"),
            "fieldname": "vehicle",
            "fieldtype": "Link",
            "options": "Fleet Vehicle",
            "width": 115,
        },
        {
            "label": _("License Plate"),
            "fieldname": "license_plate",
            "fieldtype": "Data",
            "width": 115,
        },
        {
            "label": _("Company"),
            "fieldname": "company",
            "fieldtype": "Link",
            "options": "Company",
            "width": 150,
        },
        {
            "label": _("Currency"),
            "fieldname": "currency",
            "fieldtype": "Link",
            "options": "Currency",
            "width": 85,
        },
        {
            "label": _("Distance (km)"),
            "fieldname": "distance_km",
            "fieldtype": "Float",
            "width": 100,
        },
        {
            "label": _("Actual Parts Valuation & Costed Labour"),
            "fieldname": "maintenance_cost",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 125,
        },
        {
            "label": _("Other Recorded Costs"),
            "fieldname": "other_costs",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 115,
        },
        {
            "label": _("Estimated Depreciation"),
            "fieldname": "depreciation",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 145,
        },
        {
            "label": _("Recorded Cost Before Estimated Depreciation"),
            "fieldname": "recorded_cost_before_depreciation",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 160,
        },
        {
            "label": _("Total Cost incl. Estimated Depreciation"),
            "fieldname": "total_cost",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 120,
        },
        {
            "label": _("Recorded Cost per km (excl. Estimated Depreciation)"),
            "fieldname": "recorded_cost_per_km",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 160,
            "disable_total": True,
        },
        {
            "label": _("Cost per km incl. Estimated Depreciation"),
            "fieldname": "cost_per_km",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 115,
            "disable_total": True,
        },
    ]


def _date_filters(filters, fieldname):
    conditions = []
    if filters.get("from_date"):
        conditions.append([fieldname, ">=", filters.from_date])
    if filters.get("to_date"):
        conditions.append([fieldname, "<=", filters.to_date])
    return conditions


def _estimate_depreciation(vehicle, filters):
    """Estimate straight-line depreciation, capped at the remaining depreciable basis."""
    if not vehicle.acquisition_date or not vehicle.acquisition_value:
        return 0.0

    acquisition_value = flt(vehicle.acquisition_value)
    salvage_value = flt(vehicle.salvage_value)
    rate = flt(vehicle.depreciation_rate)
    if (
        acquisition_value <= 0
        or salvage_value < 0
        or salvage_value > acquisition_value
        or not 0 < rate <= 100
    ):
        return 0.0

    acquisition_date = getdate(vehicle.acquisition_date)
    period_start = max(
        acquisition_date,
        getdate(filters.from_date) if filters.get("from_date") else acquisition_date,
    )
    period_end = min(
        getdate(filters.to_date) if filters.get("to_date") else getdate(today()),
        getdate(today()),
    )
    # Report date filters are inclusive (>= from_date and <= to_date), so a
    # one-day reporting period must accrue one day rather than zero.
    days = max(date_diff(period_end, period_start) + 1, 0)
    depreciable_value = acquisition_value - salvage_value
    elapsed_days = max(date_diff(period_start, acquisition_date), 0)
    depreciation_before_period = min(
        depreciable_value,
        depreciable_value * rate / 100.0 * elapsed_days / 365.0,
    )
    remaining_depreciable_value = max(depreciable_value - depreciation_before_period, 0)
    period_depreciation = depreciable_value * rate / 100.0 * days / 365.0
    return min(remaining_depreciable_value, period_depreciation)


def get_data(filters):
    """Aggregate all submitted maintenance and task records in two grouped queries."""
    vehicle_filters = [
        ["docstatus", "=", 1],
        ["vehicle_status", "not in", ["Retired", "Scrapped"]],
    ]
    if filters.get("company"):
        vehicle_filters.append(["company", "=", filters.company])
    if filters.get("vehicle"):
        vehicle_filters.append(["name", "=", filters.vehicle])

    vehicles = frappe.get_list(
        "Fleet Vehicle",
        fields=[
            "name",
            "license_plate",
            "company",
            "acquisition_date",
            "acquisition_value",
            "depreciation_rate",
            "salvage_value",
        ],
        filters=vehicle_filters,
        order_by="license_plate asc, name asc",
        limit=0,
    )
    if not vehicles:
        return []

    vehicle_names = [vehicle.name for vehicle in vehicles]
    company_names = sorted({vehicle.company for vehicle in vehicles if vehicle.company})
    # Fleet roles intentionally do not receive general Company read access.
    # These names come only from permission-scoped Fleet Vehicle rows.
    company_currency_rows = (
        frappe.get_all(
            "Company",
            filters={"name": ["in", company_names]},
            fields=["name", "default_currency"],
        )
        if company_names
        else []
    )
    currency_by_company = {
        row.name: row.default_currency for row in company_currency_rows
    }

    maintenance_filters = [["docstatus", "=", 1], ["vehicle", "in", vehicle_names]]
    maintenance_filters.extend(_date_filters(filters, "job_date"))
    maintenance_rows = frappe.get_list(
        "Maintenance Job Card",
        fields=[
            "vehicle",
            {"SUM": "total_parts_cost", "as": "parts_cost"},
            {"SUM": "total_labour_cost", "as": "labour_cost"},
            {"SUM": "total_other_cost", "as": "other_cost"},
        ],
        filters=maintenance_filters,
        group_by="vehicle",
        limit=0,
    )

    task_filters = [["docstatus", "=", 1], ["vehicle", "in", vehicle_names]]
    task_filters.extend(_date_filters(filters, "task_date"))
    distance_rows = frappe.get_list(
        "Operational Task",
        fields=["vehicle", {"SUM": "distance_covered", "as": "distance_km"}],
        filters=task_filters,
        group_by="vehicle",
        limit=0,
    )

    costs_by_vehicle = {row.vehicle: row for row in maintenance_rows}
    distance_by_vehicle = {row.vehicle: flt(row.distance_km) for row in distance_rows}
    data = []

    for vehicle in vehicles:
        maintenance = costs_by_vehicle.get(vehicle.name)
        parts_and_labour = (
            flt(maintenance.parts_cost) + flt(maintenance.labour_cost)
            if maintenance
            else 0
        )
        other_costs = flt(maintenance.other_cost) if maintenance else 0
        distance = distance_by_vehicle.get(vehicle.name, 0)
        depreciation = _estimate_depreciation(vehicle, filters)
        recorded_cost = parts_and_labour + other_costs
        total_cost = recorded_cost + depreciation

        data.append(
            {
                "vehicle": vehicle.name,
                "license_plate": vehicle.license_plate,
                "company": vehicle.company,
                "currency": currency_by_company.get(vehicle.company)
                or frappe.db.get_default("currency"),
                "distance_km": distance,
                "maintenance_cost": parts_and_labour,
                "other_costs": other_costs,
                "depreciation": round(depreciation, 2),
                "recorded_cost_before_depreciation": round(recorded_cost, 2),
                "total_cost": round(total_cost, 2),
                "recorded_cost_per_km": round(recorded_cost / distance, 2)
                if distance > 0
                else 0,
                "cost_per_km": round(total_cost / distance, 2) if distance > 0 else 0,
            }
        )

    if data:
        additive_fields = (
            "distance_km",
            "maintenance_cost",
            "other_costs",
            "depreciation",
            "recorded_cost_before_depreciation",
            "total_cost",
        )
        data.append(
            {
                "vehicle": _("Total"),
                **{
                    fieldname: round(sum(flt(row.get(fieldname)) for row in data), 2)
                    for fieldname in additive_fields
                },
            }
        )

    return data
