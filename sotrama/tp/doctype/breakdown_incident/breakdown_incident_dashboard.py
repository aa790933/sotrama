from frappe import _


def get_data():
    return {
        "fieldname": "breakdown_incident",
        "non_standard_fieldnames": {
            "Maintenance Job Card": "linked_breakdown_incident",
        },
        "transactions": [
            {
                "label": _("Repair"),
                "items": ["Maintenance Job Card"],
            },
        ],
    }
