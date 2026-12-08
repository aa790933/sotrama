"""Provision the Internal Material Request approval cover around ERPNext Material Request."""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import cint

INTERNAL_REQUEST_FIELD_MARKER = "Managed by Sotrama — Internal Material Request integration."
INTERNAL_REQUEST_WORKFLOW = "Sotrama Internal Material Request Workflow"


def ensure_internal_material_request_fields() -> int:
    """Add only the single integration link to the standard ERPNext Material Request."""
    if not frappe.db.exists("DocType", "Material Request"):
        return 0

    definition = {
        "fieldname": "sotrama_internal_request",
        "fieldtype": "Link",
        "label": "Sotrama Internal Request",
        "options": "Internal Material Request",
        "module": "Custom",
        "insert_after": "amended_from",
        "hidden": 1,
        "read_only": 1,
        "no_copy": 1,
        "description": INTERNAL_REQUEST_FIELD_MARKER,
        "is_system_generated": 1,
    }
    existing = frappe.db.get_value(
        "Custom Field",
        {"dt": "Material Request", "fieldname": definition["fieldname"]},
        ["fieldtype", "options", "module", "is_system_generated", "description"],
        as_dict=True,
    )
    if existing:
        owned = (
            existing.fieldtype == "Link"
            and existing.options == "Internal Material Request"
            and existing.module in ("Sotrama", "Custom")
            and existing.is_system_generated
            and INTERNAL_REQUEST_FIELD_MARKER in (existing.description or "")
        )
        if not owned:
            frappe.throw(
                _("Material Request field {0} already exists but is not owned by Sotrama.").format(
                    definition["fieldname"]
                ),
                title=_("Existing Material Request field needs review"),
            )
        return 0

    create_custom_fields({"Material Request": [definition]}, update=False)
    frappe.clear_cache(doctype="Material Request")
    ensure_material_request_permissions()
    return 1


def ensure_material_request_permissions() -> None:
    """Grant the Material Request permissions the approval roles need.

    ``frappe.permissions.add_permission`` returns early once a row exists for the
    role, level and if-owner combination, so granting one permission type per
    call only ever set the first one. Grant the whole set on that single Custom
    DocPerm row instead. Frappe refuses Submit without Write, and every role that
    acts on the workflow needs Write to save the document it moves.
    """
    if not frappe.db.exists("DocType", "Material Request"):
        return
    from frappe.permissions import add_permission, setup_custom_perms

    setup_custom_perms("Material Request")
    grants = {
        "Sotrama Requester": ("read", "write", "create", "print"),
        "Sotrama Hierarchical Approver": ("read", "write", "print"),
        "Sotrama Request Processor": ("read", "write", "print"),
        "Sotrama General Manager": ("read", "write", "submit", "print"),
    }
    changed = False
    for role, permission_types in grants.items():
        if not frappe.db.exists("Role", role):
            continue
        filters = {"parent": "Material Request", "role": role, "permlevel": 0, "if_owner": 0}
        permission_name = frappe.db.get_value("Custom DocPerm", filters, "name")
        if not permission_name:
            add_permission("Material Request", role, 0, permission_types[0])
            permission_name = frappe.db.get_value("Custom DocPerm", filters, "name")
            changed = True
        if not permission_name:
            continue
        for permission_type in permission_types:
            if frappe.db.get_value("Custom DocPerm", filters, permission_type):
                continue
            frappe.db.set_value(
                "Custom DocPerm", permission_name, permission_type, 1, update_modified=False
            )
            changed = True

    if changed:
        frappe.clear_cache(doctype="Material Request")


def _workflow_matches(workflow, states, transitions) -> bool:
    """Return whether the stored workflow already holds the wanted definition.

    Saving an unchanged workflow still runs ``Workflow.on_update``, which
    re-attempts to create the ``workflow_state`` Custom Field. Inside one process,
    Frappe defers clearing that metadata until commit, so the second save sees a
    stale meta and hits a duplicate-name IntegrityError. Skipping the no-op save
    keeps ``initialize_app`` and the after-migrate reconcile safe to call twice.
    """
    if (
        not cint(workflow.is_active)
        or not cint(workflow.override_status)
        or cint(workflow.send_email_alert)
        or workflow.workflow_state_field != "workflow_state"
    ):
        return False

    stored_states = [
        (row.state, cint(row.doc_status), row.allow_edit) for row in workflow.get("states", [])
    ]
    wanted_states = [
        (state, cint(docstatus), role) for state, docstatus, role, _style in states
    ]
    if stored_states != wanted_states:
        return False

    stored_transitions = [
        (
            row.state,
            row.action,
            row.next_state,
            row.allowed,
            row.condition or "",
            cint(row.allow_self_approval),
        )
        for row in workflow.get("transitions", [])
    ]
    return stored_transitions == list(transitions)


def _ensure_workflow_state(state: str, style: str = "Info") -> None:
    if not frappe.db.exists("Workflow State", state):
        frappe.get_doc(
            {"doctype": "Workflow State", "workflow_state_name": state, "style": style}
        ).insert(ignore_permissions=True)


def _ensure_workflow_action(action: str) -> None:
    if not frappe.db.exists("Workflow Action Master", action):
        frappe.get_doc(
            {"doctype": "Workflow Action Master", "workflow_action_name": action}
        ).insert(ignore_permissions=True)


def ensure_internal_request_workflow() -> None:
    """Create the four-stage approval workflow without changing another active workflow."""
    if not frappe.db.exists("DocType", "Internal Material Request"):
        return
    from sotrama.setup.install import ensure_roles

    ensure_roles()
    ensure_material_request_permissions()

    active_workflow = frappe.db.get_value(
        "Workflow", {"document_type": "Internal Material Request", "is_active": 1}, "name"
    )
    if active_workflow and active_workflow != INTERNAL_REQUEST_WORKFLOW:
        frappe.throw(
            _("Another active Workflow already controls Internal Material Request: {0}.").format(
                active_workflow
            ),
            title=_("Internal Material Request workflow conflict"),
        )

    marker = "Sotrama Internal Material Request workflow v1"
    exists = frappe.db.exists("Workflow", INTERNAL_REQUEST_WORKFLOW)
    if exists:
        workflow = frappe.get_doc("Workflow", INTERNAL_REQUEST_WORKFLOW)
        workflow_data = frappe.parse_json(workflow.workflow_data or "{}")
        if workflow_data.get("managed_by") != marker:
            frappe.throw(
                _("Workflow {0} exists but is not owned by Sotrama.").format(INTERNAL_REQUEST_WORKFLOW),
                title=_("Existing Workflow needs review"),
            )
    else:
        workflow = frappe.new_doc("Workflow")
        workflow.workflow_name = INTERNAL_REQUEST_WORKFLOW

    states = [
        ("Draft", "0", "Sotrama Requester", "Primary"),
        ("Pending Hierarchical Approval", "0", "Sotrama Hierarchical Approver", "Warning"),
        ("Pending Processing", "0", "Sotrama Request Processor", "Info"),
        ("Pending General Manager Approval", "0", "Sotrama General Manager", "Warning"),
        ("Approved", "1", "System Manager", "Success"),
        ("Rejected", "0", "Sotrama Requester", "Danger"),
    ]
    for state, _docstatus, _role, style in states:
        _ensure_workflow_state(state, style)

    transitions = [
        ("Draft", "Submit Request", "Pending Hierarchical Approval", "Sotrama Requester",
         "doc.sotrama_hierarchical_approver and doc.sotrama_processing_approver and doc.sotrama_general_manager_approver and doc.requester_name and doc.requester_function and doc.request_purpose", 1),
        ("Pending Hierarchical Approval", "Approve Hierarchically", "Pending Processing", "Sotrama Hierarchical Approver",
         "doc.hierarchical_approver == frappe.session.user", 0),
        ("Pending Hierarchical Approval", "Reject", "Rejected", "Sotrama Hierarchical Approver",
         "doc.hierarchical_approver == frappe.session.user", 0),
        ("Pending Processing", "Approve Processing", "Pending General Manager Approval", "Sotrama Request Processor",
         "doc.processing_approver == frappe.session.user and doc.processing_opinion == 'Favorable' and doc.processing_method", 0),
        ("Pending Processing", "Reject", "Rejected", "Sotrama Request Processor",
         "doc.processing_approver == frappe.session.user", 0),
        ("Pending General Manager Approval", "Approve", "Approved", "Sotrama General Manager",
         "doc.general_manager_approver == frappe.session.user", 0),
        ("Pending General Manager Approval", "Reject", "Rejected", "Sotrama General Manager",
         "doc.general_manager_approver == frappe.session.user", 0),
        ("Rejected", "Revise Request", "Draft", "Sotrama Requester",
         "doc.owner == frappe.session.user", 1),
    ]
    if exists and _workflow_matches(workflow, states, transitions):
        return

    for _state, action, _next_state, _role, _condition, _self_approval in transitions:
        _ensure_workflow_action(action)

    workflow.document_type = "Internal Material Request"
    workflow.is_active = 1
    workflow.override_status = 1
    workflow.send_email_alert = 0
    workflow.enable_action_confirmation = 1
    workflow.workflow_state_field = "workflow_state"
    workflow.workflow_data = frappe.as_json({"managed_by": marker})
    workflow.set("states", [])
    for state, docstatus, role, _style in states:
        workflow.append(
            "states",
            {"state": state, "doc_status": docstatus, "allow_edit": role, "send_email": 0},
        )
    workflow.set("transitions", [])
    for state, action, next_state, role, condition, allow_self_approval in transitions:
        workflow.append(
            "transitions",
            {
                "state": state,
                "action": action,
                "next_state": next_state,
                "allowed": role,
                "condition": condition,
                "allow_self_approval": allow_self_approval,
            },
        )

    if exists:
        workflow.save(ignore_permissions=True)
    else:
        workflow.insert(ignore_permissions=True)
    frappe.clear_cache(doctype="Internal Material Request")
