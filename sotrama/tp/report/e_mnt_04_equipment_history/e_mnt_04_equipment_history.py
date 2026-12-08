"""Submitted maintenance interventions for the E.MNT.04 equipment history."""

import frappe
from frappe import N_, _


def execute(filters=None):
    filters = frappe._dict(filters or {})
    vehicle_filters = [["docstatus", "=", 1]]
    if filters.get("company"):
        vehicle_filters.append(["company", "=", filters.company])
    if filters.get("vehicle"):
        vehicle_filters.append(["name", "=", filters.vehicle])
    vehicles = frappe.get_list("Fleet Vehicle", fields=["name", "license_plate", "company", "currency"], filters=vehicle_filters, limit=0)
    if not vehicles:
        return get_columns(), []
    vehicle_map = {row.name: row for row in vehicles}
    company_names = sorted({row.company for row in vehicles if row.company})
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

    job_filters = [["docstatus", "=", 1], ["vehicle", "in", list(vehicle_map)]]
    for field, op in (("from_date", ">="), ("to_date", "<=")):
        if filters.get(field):
            job_filters.append(["job_date", op, filters[field]])
    jobs = frappe.get_list(
        "Maintenance Job Card",
        fields=["name", "vehicle", "job_date", "job_nature", "job_type", "work_performed", "total_parts_cost", "total_labour_cost", "total_other_cost", "total_cost", "downtime_hours", "linked_breakdown_incident", "supplier"],
        filters=job_filters,
        order_by="job_date asc, name asc",
        limit=0,
    )
    names = [job.name for job in jobs]
    labour = frappe.get_all("Job Card Labour", fields=["parent", "mechanic_name", "hours"], filters={"parenttype": "Maintenance Job Card", "parentfield": "labour_lines", "parent": ["in", names]}, order_by="parent asc, idx asc", limit=0) if names else []
    parts = frappe.get_all("Job Card Part", fields=["parent", "item_name", "quantity"], filters={"parenttype": "Maintenance Job Card", "parentfield": "parts_used", "parent": ["in", names]}, order_by="parent asc, idx asc", limit=0) if names else []
    labour_by_parent = {}
    technicians_by_parent = {}
    for row in labour:
        labour_by_parent[row.parent] = labour_by_parent.get(row.parent, 0) + (row.hours or 0)
        if row.mechanic_name:
            technicians_by_parent.setdefault(row.parent, set()).add(row.mechanic_name)
    parts_by_parent = {}
    for row in parts:
        parts_by_parent.setdefault(row.parent, []).append(f"{row.item_name} × {row.quantity:g}")
    result = []
    for job in jobs:
        vehicle = vehicle_map.get(job.vehicle)
        parts = parts_by_parent.get(job.name, [])
        observations = job.linked_breakdown_incident or ""
        if job.work_performed:
            observations = "; ".join(filter(None, (observations, job.work_performed)))
        preventive, corrective = get_job_nature_flags(job.job_nature)
        result.append({"vehicle": job.vehicle, "license_plate": vehicle.license_plate, "company": vehicle.company, "date": job.job_date, "technician": ", ".join(sorted(technicians_by_parent.get(job.name, set()))), "nature": job.job_nature, "description": job.work_performed, "job_card": job.name, "parts": "; ".join(parts), "hours": labour_by_parent.get(job.name, 0), "subcontractor": job.supplier, "cost": job.total_cost or (job.total_parts_cost or 0) + (job.total_labour_cost or 0) + (job.total_other_cost or 0), "company_currency": currency_by_company.get(vehicle.company), "observations": observations, "preventive": preventive, "corrective": corrective, "downtime_hours": job.downtime_hours})
    return get_columns(), result


def get_job_nature_flags(job_nature):
    """Classify only explicit scheduled and corrective job types."""
    return (
        int(job_nature == "Scheduled Service"),
        int(job_nature in {"Repair", "Breakdown"}),
    )


def get_columns():
    return [
        {"label": _(label), "fieldname": field, "fieldtype": typ, "width": width, **({"options": options} if options else {})}
        # N_ marks each label for extraction while _(label) translates it at
        # render time; babel never follows a variable back to this table.
        for label, field, typ, options, width in (
            (N_("Equipment"), "vehicle", "Link", "Fleet Vehicle", 120),
            (N_("Registration"), "license_plate", "Data", None, 110),
            (N_("Company"), "company", "Link", "Company", 130),
            (N_("Intervention Date"), "date", "Date", None, 110),
            (N_("Technician(s)"), "technician", "Data", None, 120),
            (N_("Nature"), "nature", "Data", None, 110),
            (N_("Description"), "description", "Data", None, 220),
            (N_("Intervention Reference"), "job_card", "Link", "Maintenance Job Card", 150),
            (N_("Spare Parts"), "parts", "Data", None, 180),
            (N_("Intervention Hours"), "hours", "Float", None, 120),
            (N_("Subcontractor"), "subcontractor", "Link", "Supplier", 120),
            (N_("Intervention Cost"), "cost", "Currency", "company_currency", 130),
            (N_("Observations / Linked Breakdown"), "observations", "Data", None, 150),
            (N_("Preventive"), "preventive", "Check", None, 70),
            (N_("Corrective"), "corrective", "Check", None, 70),
            (N_("Downtime (h)"), "downtime_hours", "Float", None, 110),
        )
    ]
