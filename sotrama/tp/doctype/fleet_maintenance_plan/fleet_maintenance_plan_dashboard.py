from frappe import _


def get_data():
    return {
        "fieldname": "fleet_maintenance_plan",
        "non_standard_fieldnames": {
            "Maintenance Job Card": "maintenance_schedule",
        },
        "transactions": [
            {
                "label": _("Maintenance"),
                "items": ["Maintenance Job Card"],
            },
        ],
    }
