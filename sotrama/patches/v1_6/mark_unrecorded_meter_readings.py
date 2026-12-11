"""Mark blank Fleet Maintenance Plan meter readings that the old cast stored as zero.

Frappe serializes `Float` fields with `flt()`, so a reading the user never filled
was written as `0.0`. Fleet Maintenance Plan now writes an explicit
``NOT_RECORDED_SENTINEL`` for a blank reading so a genuine zero odometer can still
be recorded. Existing rows must adopt the same convention, or schedules created
before this patch keep claiming "last service at 0 km" and keep bypassing the
completion guard.
"""


def execute():
    import frappe

    from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
        METER_READING_FIELDS,
        NOT_RECORDED_SENTINEL,
    )

    if not frappe.db.table_exists("Fleet Maintenance Plan"):
        return

    # Only a stored zero the reader would otherwise accept as a real reading is
    # ambiguous. Blank columns are already treated as missing, and the sentinel is
    # not zero, so re-running this patch changes nothing.
    for fieldname in METER_READING_FIELDS:
        frappe.db.sql(
            f"""update `tabFleet Maintenance Plan`
            set `{fieldname}` = %(sentinel)s
            where `{fieldname}` = 0""",
            {"sentinel": NOT_RECORDED_SENTINEL},
        )

    frappe.db.commit()
    frappe.clear_cache(doctype="Fleet Maintenance Plan")
