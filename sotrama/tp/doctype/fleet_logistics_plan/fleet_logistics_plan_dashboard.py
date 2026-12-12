from frappe import _


def get_data():
    return {
        "fieldname": "fleet_logistics_plan",
        "non_standard_fieldnames": {
            "Operational Task": "logistics_plan",
        },
        "transactions": [
            {
                "label": _("Operations"),
                "items": ["Operational Task"],
            },
        ],
    }
