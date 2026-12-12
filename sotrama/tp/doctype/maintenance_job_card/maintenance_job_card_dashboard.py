from frappe import _


def get_data():
    return {
        "fieldname": "maintenance_job_card",
        "non_standard_fieldnames": {
            "Breakdown Incident": "linked_job_card",
            "Fleet Maintenance Plan": "last_service_job_card",
        },
        "transactions": [
            {
                "label": _("Maintenance"),
                "items": ["Breakdown Incident", "Fleet Maintenance Plan"],
            },
        ],
    }
