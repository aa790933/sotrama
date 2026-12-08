"""Permission-aware data helpers used by Builder Beta HTML elements."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_datetime, getdate, strip_html

from sotrama.tp.settings import validate_company_access


def _require_print_document(doc, doctype: str) -> None:
    if not doc or doc.doctype != doctype or not doc.name:
        frappe.throw(_("This print section is not available for the current document."))
    frappe.has_permission(doctype, "read", doc=doc, throw=True)


def _get_company(doc, fieldname: str = "company") -> str:
    company = doc.get(fieldname)
    if not company:
        frappe.throw(_("Company is required to print this register."))
    validate_company_access(company, doc.doctype)
    return company


def _plain(value) -> str:
    return strip_html(value or "").strip()


def sotrama_fleet_vehicle_print_info(doc):
    """Resolve a linked Fleet Vehicle only after checking its read/company access."""
    allowed = {
        "Fleet Vehicle",
        "Operational Task",
        "Maintenance Job Card",
        "Equipment History Printout",
        "Preventive Maintenance Summary Printout",
    }
    if not doc or doc.doctype not in allowed:
        frappe.throw(_("This vehicle information is not available for the current document."))
    vehicle_name = doc.name if doc.doctype == "Fleet Vehicle" else doc.get("vehicle")
    if not vehicle_name:
        return frappe._dict()
    frappe.has_permission("Fleet Vehicle", "read", doc=vehicle_name, throw=True)
    vehicle = frappe.get_doc("Fleet Vehicle", vehicle_name)
    if doc.get("company") and vehicle.company != doc.company:
        frappe.throw(_("The linked Fleet Vehicle belongs to another Company."))
    return frappe._dict(
        name=vehicle.name,
        license_plate=vehicle.license_plate,
        make=vehicle.vehicle_make,
        model=vehicle.model,
        category=vehicle.vehicle_category,
        current_location=vehicle.current_location,
        department=vehicle.department,
    )


def sotrama_operational_task_driver_name(doc, fieldname: str):
    """Resolve a Fleet Driver display name without exposing HRMS Employee records."""
    _require_print_document(doc, "Operational Task")
    if fieldname not in {"driver", "equipment_operator"}:
        frappe.throw(_("Unsupported Fleet Driver field."))
    driver_name = doc.get(fieldname)
    if not driver_name:
        return ""
    frappe.has_permission("Fleet Driver", "read", doc=driver_name, throw=True)
    driver = frappe.get_doc("Fleet Driver", driver_name)
    if driver.company != doc.company:
        frappe.throw(_("The selected Fleet Driver belongs to another Company."))
    return driver.driver_name


def sotrama_logistics_plan_grid(doc):
    """Build the source form's 15-day, three-line-per-vehicle planning grid."""
    _require_print_document(doc, "Fleet Logistics Plan")
    company = _get_company(doc)
    start = getdate(doc.period_start)
    days = [add_days(start, offset) for offset in range(15)]

    vehicle_names = sorted({row.fleet_vehicle for row in doc.allocations or [] if row.fleet_vehicle})
    driver_names = sorted(
        {
            name
            for row in doc.allocations or []
            for name in (row.chauffeur, row.equipment_operator)
            if name
        }
    )
    vehicles = frappe.get_list(
        "Fleet Vehicle",
        filters={"name": ["in", vehicle_names], "company": company},
        fields=["name", "license_plate", "vehicle_make", "model"],
        limit_page_length=500,
    ) if vehicle_names else []
    drivers = frappe.get_list(
        "Fleet Driver",
        filters={"name": ["in", driver_names], "company": company},
        fields=["name", "driver_name"],
        limit_page_length=500,
    ) if driver_names else []
    vehicles_by_name = {row.name: row for row in vehicles}
    drivers_by_name = {row.name: row.driver_name for row in drivers}

    grouped = defaultdict(list)
    for allocation in doc.allocations or []:
        vehicle = vehicles_by_name.get(allocation.fleet_vehicle)
        if not vehicle or allocation.status == "Cancelled":
            continue
        grouped[allocation.fleet_vehicle].append((allocation, vehicle))

    groups = []
    for vehicle_name, entries in sorted(grouped.items(), key=lambda item: item[0]):
        vehicle = entries[0][1]
        routes = []
        chauffeurs = []
        operators = []
        active_days = set()
        descriptions = []
        for allocation, _vehicle in entries:
            route = " → ".join(value for value in (allocation.origin, allocation.destination) if value)
            if route and route not in routes:
                routes.append(route)
            driver = drivers_by_name.get(allocation.chauffeur)
            operator = drivers_by_name.get(allocation.equipment_operator)
            if driver and driver not in chauffeurs:
                chauffeurs.append(driver)
            if operator and operator not in operators:
                operators.append(operator)
            if allocation.service_description:
                description = _plain(allocation.service_description)
                if description and description not in descriptions:
                    descriptions.append(description)

            if allocation.planned_start and allocation.planned_end:
                interval_start = get_datetime(allocation.planned_start)
                interval_end = get_datetime(allocation.planned_end)
                for offset, day in enumerate(days):
                    day_start = datetime.combine(day, time.min)
                    day_end = datetime.combine(add_days(day, 1), time.min)
                    if interval_start < day_end and day_start < interval_end:
                        active_days.add(offset)

        groups.append(
            frappe._dict(
                vehicle=vehicle_name,
                registration=vehicle.license_plate,
                make=vehicle.vehicle_make,
                model=vehicle.model,
                itinerary=" / ".join(routes) or " / ".join(descriptions),
                driver=" / ".join(chauffeurs),
                operator=" / ".join(operators),
                days=[offset in active_days for offset in range(15)],
            )
        )

    return frappe._dict(days=days, groups=groups, mission_order_reference=doc.mission_order_reference)


def sotrama_equipment_register_rows(doc):
    """Read the live, company-scoped Fleet Vehicle register for the printout."""
    _require_print_document(doc, "Equipment Register Printout")
    company = _get_company(doc)
    rows = frappe.get_list(
        "Fleet Vehicle",
        filters={"company": company, "docstatus": 1},
        fields=[
            "name",
            "vehicle_category",
            "vehicle_make",
            "model",
            "license_plate",
            "current_location",
            "department",
        ],
        order_by="license_plate asc",
        limit_page_length=5000,
    )
    return [
        frappe._dict(
            item=index,
            designation=" ".join(value for value in (row.vehicle_category, row.model) if value),
            make=row.vehicle_make,
            reference=row.license_plate,
            assignment=row.current_location or row.department or "",
            vehicle=row.name,
        )
        for index, row in enumerate(rows, start=1)
    ]


def sotrama_preventive_maintenance_rows(doc):
    """Return active/paused schedule definitions for the selected Fleet Vehicle."""
    _require_print_document(doc, "Preventive Maintenance Summary Printout")
    company = _get_company(doc)
    if not doc.vehicle:
        frappe.throw(_("Select a Fleet Vehicle before printing the maintenance summary."))
    vehicle = frappe.get_doc("Fleet Vehicle", doc.vehicle)
    vehicle.check_permission("read")
    if vehicle.company != company:
        frappe.throw(_("The selected Fleet Vehicle belongs to another Company."))

    plans = frappe.get_list(
        "Fleet Maintenance Plan",
        filters={"company": company, "vehicle": doc.vehicle, "status": ["in", ["Active", "Paused"]]},
        fields=[
            "name",
            "schedule_type",
            "interval_months",
            "interval_km",
            "interval_hours",
            "job_type",
            "next_due_date",
            "next_due_odometer",
            "next_due_engine_hours",
        ],
        order_by="schedule_type asc, job_type asc",
        limit_page_length=1000,
    )
    job_types = sorted({row.job_type for row in plans if row.job_type})
    descriptions = frappe.get_list(
        "Maintenance Job Type",
        filters={"name": ["in", job_types]},
        fields=["name", "description"],
        limit_page_length=500,
    ) if job_types else []
    descriptions_by_name = {row.name: _plain(row.description) for row in descriptions}

    output = []
    for row in plans:
        if row.schedule_type == "Operating Hours":
            interval = _("Every {0} operating hours").format(flt(row.interval_hours))
        elif row.schedule_type == "Mileage":
            interval = _("Every {0} km").format(flt(row.interval_km))
        else:
            interval = _("Every {0} months").format(row.interval_months or "—")
        output.append(
            frappe._dict(
                interval=interval,
                work=descriptions_by_name.get(row.job_type) or row.job_type or "",
                job_type=row.job_type,
                next_due_date=row.next_due_date,
                next_due_odometer=row.next_due_odometer,
                next_due_engine_hours=row.next_due_engine_hours,
            )
        )
    return output


def sotrama_equipment_history_rows(doc):
    """Render the source equipment-history table from submitted maintenance job cards."""
    _require_print_document(doc, "Equipment History Printout")
    company = _get_company(doc)
    if not doc.vehicle:
        frappe.throw(_("Select a Fleet Vehicle before printing its history."))
    vehicle = frappe.get_doc("Fleet Vehicle", doc.vehicle)
    vehicle.check_permission("read")
    if vehicle.company != company:
        frappe.throw(_("The selected Fleet Vehicle belongs to another Company."))

    filters = {"company": company, "vehicle": doc.vehicle, "docstatus": 1}
    if doc.from_date:
        filters["job_date"] = [">=", doc.from_date]
    if doc.to_date:
        filters.setdefault("job_date", ["<=", doc.to_date])
        if doc.from_date:
            filters["job_date"] = ["between", [doc.from_date, doc.to_date]]

    jobs = frappe.get_list(
        "Maintenance Job Card",
        filters=filters,
        fields=["name", "job_date", "job_nature", "work_performed", "diagnosis", "supplier", "total_cost", "notes", "downtime_hours"],
        order_by="job_date asc, name asc",
        limit_page_length=1000,
    )
    output = []
    for summary in jobs:
        job = frappe.get_doc("Maintenance Job Card", summary.name)
        job.check_permission("read")
        technicians = sorted(
            {
                row.mechanic_name or row.mechanic
                for row in job.get("labour_lines", [])
                if row.mechanic_name or row.mechanic
            }
        )
        labour_hours = sum(flt(row.hours) for row in job.get("labour_lines", []))
        parts = [
            "{0} × {1}".format(row.item_name or row.item, flt(row.quantity))
            for row in job.get("parts_used", [])
        ]
        subcontracting = [
            _plain(row.description)
            for row in job.get("other_costs", [])
            if row.get("description")
        ]
        output.append(
            frappe._dict(
                date=job.job_date,
                technician=" / ".join(technicians),
                nature=_("Preventive") if job.job_nature == "Scheduled Service" else _("Corrective"),
                description=_plain(job.work_performed or job.diagnosis),
                reference=job.name,
                parts=" / ".join(parts),
                hours=labour_hours or flt(job.downtime_hours),
                subcontractor=job.supplier,
                cost=job.total_cost,
                observations=_plain(job.notes),
            )
        )
    return output


def sotrama_risk_register_rows(doc):
    """Return risks for one company/process without bypassing ReportView permissions."""
    _require_print_document(doc, "Risk Opportunity Register Printout")
    company = _get_company(doc)
    if not doc.process_reference:
        frappe.throw(_("Select a Quality Procedure before printing its risk register."))
    procedure = frappe.get_doc("Quality Procedure", doc.process_reference)
    procedure.check_permission("read")
    procedure_company = procedure.get("sotrama_company")
    if procedure_company and procedure_company != company:
        frappe.throw(_("The selected Quality Procedure belongs to another Company."))

    process_step_names = [row.name for row in procedure.get("processes", [])]
    if not process_step_names:
        return []
    rows = frappe.get_list(
        "Risk Opportunity",
        filters={"company": company, "process_reference": ["in", process_step_names]},
        fields=["name", "risk_type", "risk_description", "evaluation", "action_plan", "deadline", "responsible", "evidence_record"],
        order_by="creation asc, name asc",
        limit_page_length=1000,
    )
    return [
        frappe._dict(
            risk=_plain(row.risk_description),
            evaluation=row.evaluation,
            action=_plain(row.action_plan),
            deadline=row.deadline,
            responsible=row.responsible,
            record=_plain(row.evidence_record),
            name=row.name,
        )
        for row in rows
    ]


def sotrama_quality_review_history(doc):
    """Render up to three most recent standard ERPNext Quality Reviews for a Quality Goal."""
    _require_print_document(doc, "Quality Goal")
    company = _get_company(doc, "sotrama_company")
    reviews = frappe.get_list(
        "Quality Review",
        filters={"goal": doc.name, "sotrama_company": company},
        fields=["name", "date", "status", "additional_information"],
        order_by="date desc, creation desc",
        limit_page_length=3,
    )
    output = []
    for summary in reversed(reviews):
        review = frappe.get_doc("Quality Review", summary.name)
        review.check_permission("read")
        if review.get("sotrama_company") != company:
            continue
        output.append(
            frappe._dict(
                date=review.date,
                status=review.status,
                analysis=_plain(review.additional_information),
                objectives=[
                    frappe._dict(
                        objective=row.objective,
                        target=row.target,
                        uom=row.uom,
                        actual_value=row.get("sotrama_actual_value"),
                        analysis=_plain(row.review),
                        status=row.status,
                    )
                    for row in review.get("reviews", [])
                ],
            )
        )
    return output


def sotrama_quality_procedure_goals(doc):
    """Read standard Quality Goals and objective targets linked to a process."""
    _require_print_document(doc, "Quality Procedure")
    company = doc.get("sotrama_company")
    if company:
        validate_company_access(company, "Quality Procedure")
    goals = frappe.get_list(
        "Quality Goal",
        filters={"procedure": doc.name},
        fields=["name", "goal", "frequency", "date", "weekday"],
        order_by="name asc",
        limit_page_length=500,
    )
    output = []
    for summary in goals:
        goal = frappe.get_doc("Quality Goal", summary.name)
        goal.check_permission("read")
        if goal.get("sotrama_company") not in ((None, "", company) if company else (None, "")):
            continue
        output.append(
            frappe._dict(
                name=goal.name,
                goal=goal.goal,
                frequency=goal.frequency,
                objectives=[
                    frappe._dict(
                        objective=row.objective,
                        target=row.target,
                        uom=row.uom,
                        formula=row.get("sotrama_formula"),
                    )
                    for row in goal.get("objectives", [])
                ],
            )
        )
    return output


def sotrama_tool_custody_items(doc, return_movement: bool = False):
    """Read the standard Stock Entry lines referenced by a Tool Custody Voucher."""
    _require_print_document(doc, "Tool Custody Voucher")
    company = _get_company(doc)
    entry_name = doc.return_stock_entry if return_movement else doc.stock_entry
    if not entry_name:
        return []
    frappe.has_permission("Stock Entry", "read", doc=entry_name, throw=True)
    entry = frappe.get_doc("Stock Entry", entry_name)
    if entry.company != company or entry.purpose != "Material Transfer" or entry.docstatus != 1:
        frappe.throw(_("The linked Stock Entry must be a submitted Material Transfer for the same Company."))
    return [
        frappe._dict(
            item=row.item_code,
            description=_plain(row.description or row.item_name),
            reference=row.serial_and_batch_bundle or row.serial_no or row.batch_no or "",
            qty=flt(row.transfer_qty),
            uom=row.uom,
        )
        for row in entry.items
    ]


def sotrama_internal_request_items(doc):
    """Read item rows from the linked standard ERPNext Material Request."""
    _require_print_document(doc, "Internal Material Request")
    if not doc.material_request:
        return []
    frappe.has_permission("Material Request", "read", doc=doc.material_request, throw=True)
    request = frappe.get_doc("Material Request", doc.material_request)
    if request.company != doc.company or request.get("sotrama_internal_request") != doc.name:
        frappe.throw(_("The linked Material Request does not match this approval cover sheet."))
    return [
        frappe._dict(
            item=row.item_code,
            description=_plain(row.description or row.item_name),
            qty=flt(row.qty),
            uom=row.uom,
            required_by=row.schedule_date,
            warehouse=row.warehouse,
            project=row.project,
            cost_center=row.cost_center,
        )
        for row in request.items
    ]
