"""Frappe app installation lifecycle."""

import frappe

from sotrama.roles import INSTALL_ROLES
from sotrama.setup.masters import ensure_default_masters


def ensure_roles():
    """Create the app roles before DocTypes and Role Profiles sync."""
    for role_name in INSTALL_ROLES:
        if not frappe.db.exists("Role", role_name):
            frappe.get_doc(
                {
                    "doctype": "Role",
                    "role_name": role_name,
                    "desk_access": 1,
                }
            ).insert(ignore_permissions=True)


def repair_orphaned_module_definitions():
    """Remove stale Sotrama Module Def rows so Frappe can recreate them.

    Frappe's installer creates Module Def records before syncing DocTypes. A
    previous interrupted install can leave a row for one of this app's modules.
    ``add_module_defs`` unconditionally inserts those names on a normal install,
    so normalize by deleting only a non-custom row owned by Sotrama or by no app.
    The installer recreates it immediately afterwards. Never delete a row owned
    by another app or a custom module; Frappe handles custom-name clashes itself.
    """
    if not frappe.db.table_exists("Module Def"):
        return

    for module_name in frappe.get_module_list("sotrama"):
        existing = frappe.db.get_value(
            "Module Def", module_name, ["app_name", "custom"], as_dict=True
        )
        if not existing or existing.custom in (1, "1", True):
            continue
        if existing.app_name and existing.app_name != "sotrama":
            frappe.throw(
                frappe._(
                    "The module {0} already belongs to app {1}. Sotrama will not change another app's module ownership. "
                    "Review the existing Module Def before installing Sotrama."
                ).format(module_name, existing.app_name),
                title=frappe._("Module ownership conflict"),
            )

        frappe.db.delete("Module Def", {"name": module_name})


def prepare_before_install():
    """Prepare only Sotrama-owned records before Frappe syncs its modules."""
    ensure_roles()
    # File is a core DocType and already exists before this app is synced. Create
    # the security marker now, before Frappe stamps this app's patches complete.
    from sotrama.permissions import (
        _ensure_driver_file_privacy_field,
        _ensure_fleet_file_privacy_field,
    )

    _ensure_driver_file_privacy_field()
    _ensure_fleet_file_privacy_field()
    repair_orphaned_module_definitions()


def initialize_app():
    """Initialize idempotent Fleet reference masters after DocType sync."""
    from sotrama.setup.material_request import (
        ensure_internal_material_request_fields,
        ensure_internal_request_workflow,
    )
    from sotrama.setup.quality import ensure_quality_procedure_profile_fields
    from sotrama.setup.stock_entry import ensure_stock_entry_document_fields
    from sotrama.sotrama.document_control import ensure_print_templates_for_existing_companies

    ensure_roles()
    ensure_stock_entry_document_fields()
    ensure_quality_procedure_profile_fields()
    ensure_internal_material_request_fields()
    ensure_internal_request_workflow()
    ensure_print_templates_for_existing_companies()
    ensure_default_masters()
    ensure_fleet_report_company_select_access()
    ensure_quality_procedure_read_access()


def ensure_quality_procedure_read_access():
    """Allow Fleet roles to reference ERPNext Quality Procedures without editing them."""
    if not frappe.db.exists("DocType", "Quality Procedure"):
        return

    from frappe.core.doctype.doctype.doctype import validate_permissions_for_doctype
    from frappe.permissions import add_permission, setup_custom_perms

    setup_custom_perms("Quality Procedure")

    for role in ("Fleet Manager", "Workshop"):
        if not frappe.db.exists("Role", role):
            continue
        filters = {
            "parent": "Quality Procedure",
            "role": role,
            "permlevel": 0,
            "if_owner": 0,
        }
        current_read = frappe.db.get_value("Custom DocPerm", filters, "read")
        if current_read is None:
            add_permission("Quality Procedure", role, 0, "read")
        elif not current_read:
            permission_name = frappe.db.get_value("Custom DocPerm", filters, "name")
            frappe.db.set_value(
                "Custom DocPerm", permission_name, "read", 1, update_modified=False
            )
            validate_permissions_for_doctype("Quality Procedure")


def ensure_fleet_report_company_select_access():
    """Give Fleet Manager and Workshop select access on Company.

    Deliberately additive: `setup_custom_perms` copies the standard Company
    DocPerms, and those already grant these roles read. Only `select` is raised
    here, and a role that is missing entirely gets a select-only row, which is
    what a report filter needs for a Company link lookup.
    """
    if not frappe.db.exists("DocType", "Company"):
        return

    from frappe.core.doctype.doctype.doctype import validate_permissions_for_doctype
    from frappe.permissions import add_permission

    changed = False
    needs_validation = False
    for role in ("Fleet Manager", "Workshop"):
        if not frappe.db.exists("Role", role):
            continue
        filters = {
            "parent": "Company",
            "role": role,
            "permlevel": 0,
            "if_owner": 0,
        }
        permission_name = frappe.db.get_value("Custom DocPerm", filters, "name")
        if not permission_name:
            add_permission("Company", role, 0, "select")
            permission_name = frappe.db.get_value("Custom DocPerm", filters, "name")
            changed = True
        if permission_name and not frappe.db.get_value(
            "Custom DocPerm", filters, "select"
        ):
            frappe.db.set_value(
                "Custom DocPerm", permission_name, "select", 1, update_modified=False
            )
            changed = True
            needs_validation = True

    if changed:
        if needs_validation:
            validate_permissions_for_doctype("Company")
        frappe.clear_cache(doctype="Company")


def recover_incomplete_install():
    """Reconcile schema extensions and retry first-time defaults when needed."""
    from sotrama.setup.material_request import (
        ensure_internal_material_request_fields,
        ensure_internal_request_workflow,
    )
    from sotrama.setup.quality import ensure_quality_procedure_profile_fields
    from sotrama.setup.stock_entry import ensure_stock_entry_document_fields

    ensure_roles()
    ensure_fleet_report_company_select_access()
    # This is a supported runtime extension, not a Frappe hook key. Reconcile it
    # on every migrate, including sites whose first-install marker is already set.
    ensure_stock_entry_document_fields()
    ensure_quality_procedure_profile_fields()
    ensure_internal_material_request_fields()
    ensure_internal_request_workflow()
    if not frappe.db.table_exists("Sotrama Settings"):
        return
    if frappe.db.get_single_value("Sotrama Settings", "setup_initialized"):
        ensure_quality_procedure_read_access()
        return
    initialize_app()
