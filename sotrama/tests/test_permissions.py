import json
import uuid
from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, getdate, now_datetime

from sotrama.tests.helpers import (
    _call_controller_method,
    _get_test_company,
    _sotrama_package_path,
)

# Frappe integration tests for Sotrama permissions behavior.


class TestTpSettingsFieldPermissions(IntegrationTestCase):
    """Single-value RPCs must not bypass TP Settings field permlevels."""

    def test_single_value_and_value_endpoints_enforce_tp_settings_permlevels(self):
        from sotrama.permissions import (
            COMPANY_SCOPED_FLEET_DOCTYPES,
            get_list_with_tp_settings_permissions,
            get_single_value_with_tp_settings_field_permissions,
            get_value_with_tp_settings_field_permissions,
            prevent_unsafe_fleet_docsharing,
            remove_unsafe_fleet_docshares,
            tp_company_defaults_query_conditions,
            tp_settings_query_conditions,
            validate_link_and_fetch_without_tp_settings_singleton,
        )

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("frappe.has_permission", return_value=True),
            self.assertRaises(frappe.PermissionError),
        ):
            get_single_value_with_tp_settings_field_permissions(
                "TP Settings", "require_employee_link"
            )

        with (
            patch.dict(frappe.session, {"user": "hr@example.invalid"}),
            patch("frappe.get_roles", return_value=["HR Manager"]),
            patch("frappe.has_permission", return_value=True),
            self.assertRaises(frappe.PermissionError),
        ):
            get_single_value_with_tp_settings_field_permissions(
                "TP Settings", "default_company"
            )

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("frappe.has_permission", return_value=True),
            self.assertRaises(frappe.PermissionError),
        ):
            get_value_with_tp_settings_field_permissions(
                "TP Settings",
                "driver_document_alert_days",
                filters={"name": "TP Settings"},
            )

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("frappe.has_permission", return_value=True),
            self.assertRaises(frappe.PermissionError),
        ):
            get_value_with_tp_settings_field_permissions(
                "TP Settings", "driver_document_alert_days", filters={}
            )

        for doctype in ("TP Settings", "TP Company Defaults"):
            with self.assertRaises(frappe.PermissionError):
                validate_link_and_fetch_without_tp_settings_singleton(
                    doctype, "TP Settings", ["default_company"]
                )

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            self.assertRaises(frappe.PermissionError),
        ):
            get_list_with_tp_settings_permissions(
                "TP Settings", fields=["default_company"]
            )

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            self.assertRaises(frappe.PermissionError),
        ):
            get_list_with_tp_settings_permissions(
                "TP Company Defaults",
                fields=["company", "default_cost_center"],
                filters={"parent": "TP Settings"},
                parent="TP Settings",
            )

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            self.assertRaises(frappe.PermissionError),
        ):
            get_value_with_tp_settings_field_permissions(
                "TP Company Defaults",
                "company",
                filters={"parent": "TP Settings"},
                parent="TP Settings",
            )

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
        ):
            self.assertEqual(tp_company_defaults_query_conditions(), "1=0")
            self.assertEqual(tp_settings_query_conditions(), "1=0")

        with (
            patch.dict(frappe.session, {"user": "system@example.invalid"}),
            patch("frappe.get_roles", return_value=["System Manager"]),
        ):
            self.assertIsNone(tp_company_defaults_query_conditions())
            self.assertIsNone(tp_settings_query_conditions())

        for doctype in ("TP Settings", "TP Company Defaults"):
            with self.assertRaises(frappe.PermissionError):
                prevent_unsafe_fleet_docsharing(
                    frappe._dict(share_doctype=doctype, read=1)
                )

        fleet_share = frappe._dict(
            share_doctype="Fleet Vehicle",
            share_name="VEH-001",
            user="recipient@example.invalid",
            everyone=0,
            read=1,
        )
        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_unsafe_fleet_docsharing(fleet_share)

        target = frappe._dict(doctype="Fleet Vehicle", name="VEH-001")
        with (
            patch.dict(frappe.session, {"user": "system@example.invalid"}),
            patch("frappe.get_roles", return_value=["System Manager"]),
            patch("frappe.get_doc", return_value=target),
            patch("frappe.has_permission", return_value=True) as has_permission,
        ):
            prevent_unsafe_fleet_docsharing(fleet_share)
        has_permission.assert_called_once_with(
            "Fleet Vehicle",
            "read",
            doc=target,
            user="recipient@example.invalid",
            ignore_share_permissions=True,
        )

        with (
            patch.dict(frappe.session, {"user": "system@example.invalid"}),
            patch("frappe.get_roles", return_value=["System Manager"]),
            patch(
                "frappe.get_doc",
                return_value=frappe._dict(doctype="Fleet Vehicle", name="VEH-001"),
            ),
            patch("frappe.has_permission", return_value=False),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_unsafe_fleet_docsharing(fleet_share)

        everyone_share = frappe._dict(
            share_doctype="Fleet Vehicle",
            share_name="VEH-001",
            user=None,
            everyone=1,
            read=1,
        )
        with (
            patch.dict(frappe.session, {"user": "system@example.invalid"}),
            patch("frappe.get_roles", return_value=["System Manager"]),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_unsafe_fleet_docsharing(everyone_share)

        with (
            patch.dict(frappe.session, {"user": "system@example.invalid"}),
            patch("frappe.get_roles", return_value=["System Manager"]),
        ):
            prevent_unsafe_fleet_docsharing(
                frappe._dict(
                    share_doctype="Fleet Vehicle", read=0, write=0, submit=0, share=0
                )
            )

        prevent_unsafe_fleet_docsharing(frappe._dict(share_doctype="Vehicle Make"))

        with (
            patch(
                "frappe.get_doc",
                return_value=frappe._dict(
                    name="FILE-PRIVATE", sotrama_private_driver_attachment=1
                ),
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_unsafe_fleet_docsharing(
                frappe._dict(share_doctype="File", share_name="FILE-PRIVATE", read=1)
            )

        for doctype in ("TP Settings", "TP Company Defaults"):
            prevent_unsafe_fleet_docsharing(
                frappe._dict(share_doctype=doctype, read=0, write=0, submit=0, share=0)
            )
        with patch(
            "frappe.get_doc",
            return_value=frappe._dict(
                name="FILE-PRIVATE", sotrama_private_driver_attachment=1
            ),
        ):
            prevent_unsafe_fleet_docsharing(
                frappe._dict(
                    share_doctype="File",
                    share_name="FILE-PRIVATE",
                    read=0,
                    write=0,
                    submit=0,
                    share=0,
                )
            )

        shares = [
            frappe._dict(
                name="safe-share",
                owner="system@example.invalid",
                share_doctype="Fleet Vehicle",
                share_name="VEH-001",
                user="allowed@example.invalid",
                everyone=0,
                read=1,
                write=0,
                submit=0,
                share=0,
            ),
            frappe._dict(
                name="unsafe-share",
                owner="fleet@example.invalid",
                share_doctype="Fleet Vehicle",
                share_name="VEH-002",
                user="denied@example.invalid",
                everyone=0,
                read=1,
                write=0,
                submit=0,
                share=0,
            ),
            frappe._dict(
                name="everyone-share",
                owner="system@example.invalid",
                share_doctype="Fleet Vehicle",
                share_name="VEH-003",
                user=None,
                everyone=1,
                read=1,
                write=0,
                submit=0,
                share=0,
            ),
            frappe._dict(
                name="unauthorized-share",
                owner="system@example.invalid",
                share_doctype="Fleet Vehicle",
                share_name="VEH-004",
                user="restricted@example.invalid",
                everyone=0,
                read=1,
                write=0,
                submit=0,
                share=0,
            ),
        ]
        with (
            patch("frappe.db.delete") as delete,
            patch(
                "frappe.get_all",
                side_effect=[
                    [],
                    shares,
                    [frappe._dict(name="private-file-share", share_name="FILE-001")],
                ],
            ) as get_all,
            patch(
                "frappe.get_doc",
                side_effect=lambda doctype, name: (
                    frappe._dict(
                        name=name,
                        sotrama_private_driver_attachment=1,
                    )
                    if doctype == "File"
                    else frappe._dict(name=name)
                ),
            ),
            patch("frappe.has_permission", side_effect=[True, False]) as has_permission,
            patch(
                "frappe.get_roles",
                side_effect=lambda user: (
                    ["System Manager"]
                    if user.startswith("system")
                    else ["Fleet Manager"]
                ),
            ),
        ):
            remove_unsafe_fleet_docshares()
        self.assertEqual(get_all.call_args_list[0].args, ("DocShare",))
        self.assertEqual(
            get_all.call_args_list[0].kwargs,
            {
                "filters": {
                    "share_doctype": ["in", ["TP Settings", "TP Company Defaults"]]
                },
                "or_filters": None,
                "fields": ["name"],
            },
        )
        self.assertEqual(
            get_all.call_args_list[1].args,
            ("DocShare",),
        )
        self.assertEqual(
            get_all.call_args_list[1].kwargs,
            {
                "filters": {
                    "share_doctype": ["in", sorted(COMPANY_SCOPED_FLEET_DOCTYPES)]
                },
                "or_filters": None,
                "fields": [
                    "name",
                    "owner",
                    "share_doctype",
                    "share_name",
                    "user",
                    "everyone",
                    "read",
                    "write",
                    "submit",
                    "share",
                ],
            },
        )
        self.assertEqual(
            get_all.call_args_list[2].args,
            ("DocShare",),
        )
        self.assertEqual(
            get_all.call_args_list[2].kwargs,
            {
                "filters": {"share_doctype": "File"},
                "or_filters": None,
                "fields": ["name", "share_name"],
            },
        )
        self.assertEqual(has_permission.call_count, 2)
        delete.assert_any_call("DocShare", {"name": "private-file-share"})
        delete.assert_any_call("DocShare", {"name": "unsafe-share"})
        delete.assert_any_call("DocShare", {"name": "everyone-share"})
        delete.assert_any_call("DocShare", {"name": "unauthorized-share"})
        deleted_names = [
            call.args[1].get("name")
            for call in delete.call_args_list
            if len(call.args) > 1 and isinstance(call.args[1], dict)
        ]
        self.assertNotIn("safe-share", deleted_names)

        with (
            patch.dict(frappe.session, {"user": "hr@example.invalid"}),
            patch("frappe.get_roles", return_value=["HR Manager"]),
            patch("frappe.has_permission", return_value=True),
            patch("frappe.client.get_single_value", return_value="1"),
        ):
            self.assertEqual(
                get_single_value_with_tp_settings_field_permissions(
                    "TP Settings", "require_employee_link"
                ),
                "1",
            )

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("frappe.has_permission", return_value=True),
            self.assertRaises(frappe.PermissionError),
        ):
            get_value_with_tp_settings_field_permissions(
                "TP Settings", "default_company"
            )

    def test_fleet_docshare_cannot_override_company_user_permissions(self):
        from sotrama.permissions import enforce_fleet_company_user_permissions

        vehicle = frappe._dict(doctype="Fleet Vehicle", name="VEH-001", company="COMPANY-B")
        with (
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch(
                "sotrama.tp.settings.validate_company_access",
                side_effect=frappe.PermissionError,
            ) as validate_company,
            self.assertRaises(frappe.PermissionError),
        ):
            enforce_fleet_company_user_permissions(
                vehicle, user="fleet@example.invalid", ptype="read"
            )
        validate_company.assert_called_once_with(
            "COMPANY-B", "Fleet Vehicle", user="fleet@example.invalid"
        )

        with (
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("sotrama.tp.settings.validate_company_access"),
            patch("frappe.permissions.has_user_permission", return_value=False),
            self.assertRaises(frappe.PermissionError),
        ):
            enforce_fleet_company_user_permissions(
                vehicle, user="fleet@example.invalid", ptype="read"
            )

        with (
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("sotrama.tp.settings.validate_company_access"),
            patch("frappe.permissions.has_user_permission", return_value=True),
        ):
            self.assertTrue(
                enforce_fleet_company_user_permissions(
                    vehicle, user="fleet@example.invalid", ptype="read"
                )
            )

    def test_share_cleanup_runs_after_user_permission_and_fleet_company_changes(self):
        from sotrama.permissions import (
            remove_unsafe_fleet_docshares_for_document,
            remove_unsafe_fleet_docshares_for_user,
        )

        with patch("sotrama.permissions.remove_unsafe_fleet_docshares") as cleanup:
            remove_unsafe_fleet_docshares_for_user(
                frappe._dict(doctype="User Permission", user="fleet@example.invalid")
            )
            cleanup.assert_called_once_with(user="fleet@example.invalid")

        with patch("sotrama.permissions.remove_unsafe_fleet_docshares") as cleanup:
            remove_unsafe_fleet_docshares_for_user(
                frappe._dict(doctype="User", name="fleet@example.invalid")
            )
            cleanup.assert_called_once_with(
                user="fleet@example.invalid", owner="fleet@example.invalid"
            )

        with patch("sotrama.permissions.remove_unsafe_fleet_docshares") as cleanup:
            remove_unsafe_fleet_docshares_for_user(
                frappe._dict(
                    doctype="Has Role",
                    parenttype="User",
                    parent="fleet@example.invalid",
                )
            )
            cleanup.assert_called_once_with(
                user="fleet@example.invalid", owner="fleet@example.invalid"
            )

        with patch("sotrama.permissions.remove_unsafe_fleet_docshares") as cleanup:
            remove_unsafe_fleet_docshares_for_document(
                frappe._dict(doctype="Fleet Vehicle", name="VEH-001")
            )
            cleanup.assert_called_once_with(doctype="Fleet Vehicle", name="VEH-001")

    def test_deleted_fleet_record_cannot_leave_a_stale_docshare(self):
        from sotrama.permissions import remove_unsafe_fleet_docshares

        share = frappe._dict(
            name="SHARE-STALE",
            owner="system@example.invalid",
            share_doctype="Fleet Vehicle",
            share_name="VEH-DELETED",
            user="fleet@example.invalid",
            everyone=0,
            read=1,
            write=0,
            submit=0,
            share=0,
        )
        with (
            patch("frappe.get_all", return_value=[share]),
            patch("frappe.get_roles", return_value=["System Manager"]),
            patch("frappe.get_doc", side_effect=frappe.DoesNotExistError),
            patch("frappe.db.delete") as delete,
        ):
            remove_unsafe_fleet_docshares(doctype="Fleet Vehicle", name="VEH-DELETED")
        delete.assert_called_once_with("DocShare", {"name": "SHARE-STALE"})

    def test_role_demotion_removes_shares_owned_by_former_system_manager(self):
        from sotrama.permissions import remove_unsafe_fleet_docshares

        share = frappe._dict(
            name="SHARE-OWNED",
            owner="former-manager@example.invalid",
            share_doctype="Fleet Vehicle",
            share_name="VEH-001",
            user="recipient@example.invalid",
            everyone=0,
            read=1,
            write=0,
            submit=0,
            share=0,
        )
        with (
            patch("frappe.get_all", side_effect=[[], [share], []]) as get_all,
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("frappe.db.delete") as delete,
        ):
            remove_unsafe_fleet_docshares(
                user="former-manager@example.invalid",
                owner="former-manager@example.invalid",
            )
        delete.assert_called_once_with("DocShare", {"name": "SHARE-OWNED"})
        self.assertEqual(
            get_all.call_args_list[1].kwargs["or_filters"],
            [
                ["DocShare", "user", "=", "former-manager@example.invalid"],
                ["DocShare", "owner", "=", "former-manager@example.invalid"],
            ],
        )

    def test_share_cleanup_preserves_original_owner_filter_for_file_shares(self):
        from sotrama.permissions import remove_unsafe_fleet_docshares

        share = frappe._dict(
            name="SHARE-RECEIVED",
            owner="system@example.invalid",
            share_doctype="Fleet Vehicle",
            share_name="VEH-001",
            user="former-manager@example.invalid",
            everyone=0,
            read=1,
            write=0,
            submit=0,
            share=0,
        )
        with (
            patch("frappe.get_all", side_effect=[[], [share], []]) as get_all,
            patch("frappe.get_roles", return_value=["System Manager"]),
            patch("frappe.get_doc", return_value=frappe._dict(name="VEH-001")),
            patch("frappe.has_permission", return_value=True),
        ):
            remove_unsafe_fleet_docshares(
                user="former-manager@example.invalid",
                owner="former-manager@example.invalid",
            )

        self.assertEqual(
            get_all.call_args_list[2].kwargs["or_filters"],
            [
                ["DocShare", "user", "=", "former-manager@example.invalid"],
                ["DocShare", "owner", "=", "former-manager@example.invalid"],
            ],
        )

    def test_non_system_manager_cannot_change_company_defaults_but_can_save_other_settings(
        self,
    ):
        previous = frappe.new_doc("TP Settings")
        previous.default_company = "COMPANY-A"
        previous.append("company_defaults", {"company": "COMPANY-A", "active": 1})
        current = frappe.new_doc("TP Settings")
        current.default_company = "COMPANY-B"
        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch.object(current, "get_doc_before_save", return_value=previous),
        ):
            current._validate_company_defaults_permissions()

        self.assertEqual(current.default_company, "COMPANY-A")
        self.assertEqual(current.company_defaults[0].company, "COMPANY-A")

        new_settings = frappe.new_doc("TP Settings")
        new_settings.default_company = "COMPANY-B"
        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            self.assertRaises(frappe.PermissionError),
        ):
            new_settings._validate_company_defaults_permissions()

    def test_docshare_allows_only_system_manager_with_recipient_company_scope(self):
        from sotrama.permissions import prevent_unsafe_fleet_docsharing

        share = frappe._dict(
            share_doctype="Fleet Vehicle",
            share_name="VEH-001",
            user="recipient@example.invalid",
            everyone=0,
            read=1,
        )
        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_unsafe_fleet_docsharing(share)

        with (
            patch.dict(frappe.session, {"user": "system@example.invalid"}),
            patch("frappe.get_roles", return_value=["System Manager"]),
            patch("frappe.get_doc", return_value=frappe._dict(name="VEH-001")),
            patch("frappe.has_permission", return_value=False),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_unsafe_fleet_docsharing(share)


class TestFleetLinkedDocumentPermissions(IntegrationTestCase):
    def test_linked_document_access_checks_the_exact_target_record(self):
        from sotrama.tp.validation import validate_linked_document_read_permission

        with (
            patch("frappe.has_permission", side_effect=frappe.PermissionError) as check,
            self.assertRaises(frappe.PermissionError),
        ):
            validate_linked_document_read_permission("Fleet Vehicle", "VEH-COMPANY-B")

        check.assert_called_once_with(
            "Fleet Vehicle", "read", doc="VEH-COMPANY-B", throw=True
        )

        with patch("frappe.has_permission", return_value=True) as check:
            validate_linked_document_read_permission("Fleet Vehicle", None)
        check.assert_not_called()

    def test_active_driver_projection_checks_employee_company_scope(self):
        from sotrama.tp.validation import validate_active_driver

        driver = frappe._dict(
            company="COMPANY-A",
            status="Active",
            docstatus=1,
            employee="EMP-001",
            license_expiry=None,
            medical_expiry=None,
            safety_training_expiry=None,
        )
        employee = frappe._dict(company="COMPANY-A", status="Active")
        with (
            patch("frappe.has_permission", return_value=True),
            patch("frappe.db.get_value", side_effect=[driver, employee]) as get_value,
            patch(
                "sotrama.tp.validation.get_tp_setting",
                side_effect=lambda key, default=0: (
                    1 if key == "require_active_employee_for_active_driver" else 0
                ),
            ),
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
        ):
            validate_active_driver("DRV-001", "COMPANY-A")

        validate_company.assert_any_call("COMPANY-A", "Fleet Driver")
        validate_company.assert_any_call("COMPANY-A", "Employee")
        self.assertEqual(
            get_value.call_args_list[1].args[:2],
            ("Employee", {"name": "EMP-001", "company": "COMPANY-A"}),
        )

    def test_transport_activity_cannot_be_used_to_bypass_task_type(self):
        from sotrama.tp.doctype.operational_task.operational_task import OperationalTask

        task = frappe._dict(
            vehicle="VEH-COMPANY-A",
            company="COMPANY-A",
            task_type="Earthmoving",
            transport_kind="Goods Transport",
            project=None,
        )
        with (
            patch("frappe.has_permission", return_value=True),
            patch(
                "frappe.db.get_value",
                return_value=frappe._dict(
                    vehicle_status="Active", company="COMPANY-A", docstatus=1
                ),
            ),
            patch("sotrama.tp.settings.validate_company_access"),
            self.assertRaises(frappe.ValidationError),
        ):
            OperationalTask._validate_vehicle(task)

    def test_vehicle_availability_only_blocks_new_or_changed_operational_tasks(self):
        task = frappe.new_doc("Operational Task")
        task.vehicle = "VEHICLE-A"
        task.company = "COMPANY-A"
        task.task_type = "Earthmoving"
        unavailable_vehicle = frappe._dict(
            vehicle_status="Out of Service", company="COMPANY-A", docstatus=1
        )
        with (
            patch("frappe.has_permission", return_value=True),
            patch("frappe.db.get_value", return_value=unavailable_vehicle),
            patch("sotrama.tp.settings.validate_company_access"),
            self.assertRaises(frappe.ValidationError),
        ):
            task._validate_vehicle()

        with (
            patch.object(
                task,
                "get_doc_before_save",
                return_value=frappe._dict(vehicle=task.vehicle),
            ),
            patch("frappe.has_permission", return_value=True),
            patch("frappe.db.get_value", return_value=unavailable_vehicle),
            patch("sotrama.tp.settings.validate_company_access"),
        ):
            task._validate_vehicle()

    def test_transport_task_requires_an_explicit_activity(self):
        from sotrama.tp.doctype.operational_task.operational_task import OperationalTask

        task = frappe._dict(
            vehicle="VEH-COMPANY-A",
            company="COMPANY-A",
            task_type="Transport",
            transport_kind=None,
            project=None,
        )
        with (
            patch("frappe.has_permission", return_value=True),
            patch(
                "frappe.db.get_value",
                return_value=frappe._dict(
                    vehicle_status="Active", company="COMPANY-A", docstatus=1
                ),
            ),
            patch("sotrama.tp.settings.validate_company_access"),
            self.assertRaises(frappe.ValidationError),
        ):
            OperationalTask._validate_vehicle(task)

    def test_transport_submission_waits_for_regulatory_confirmation(self):
        from sotrama.tp.doctype.operational_task.operational_task import OperationalTask

        task = frappe._dict(
            name="OT-EVIDENCE-001",
            task_type="Transport",
            transport_kind="Goods Transport",
            transport_basis="Own-Account Transport",
            origin="Algiers",
            destination="Oran",
            transport_regulatory_status="To Be Confirmed",
        )
        with self.assertRaises(frappe.ValidationError):
            OperationalTask._validate_transport_regulatory_applicability(task)

    def test_own_account_transport_requires_authority_evidence_before_regulated_submission(
        self,
    ):
        from sotrama.tp.doctype.operational_task.operational_task import OperationalTask

        task = frappe.new_doc("Operational Task")
        task.task_type = "Transport"
        task.transport_kind = "Goods Transport"
        task.transport_basis = "Own-Account Transport"
        task.transport_regulatory_status = "Regulated"
        task.origin = "Algiers"
        task.destination = "Oran"
        task.driver = "DRV-001"
        task.transport_authority_reference = "DECISION-001"
        task.transport_authority_decision_date = "2026-10-01"
        task.transport_authority_evidence = "/private/files/authority-decision.pdf"
        with (
            patch(
                "sotrama.tp.validation.validate_professional_transport_certificate"
            ) as validate_certificate,
            patch(
                "frappe.db.get_value",
                return_value=frappe._dict(name="FILE-AUTHORITY-001", is_remote_file=0),
            ),
            patch("frappe.has_permission", return_value=True),
        ):
            OperationalTask._validate_transport_regulatory_applicability(task)
        validate_certificate.assert_called_once_with("DRV-001", "Goods Transport")

    def test_nonregulated_transport_requires_official_authority_evidence(self):
        from sotrama.tp.doctype.operational_task.operational_task import OperationalTask

        incomplete_task = frappe.new_doc("Operational Task")
        incomplete_task.task_type = "Transport"
        incomplete_task.transport_kind = "Goods Transport"
        incomplete_task.transport_basis = "Own-Account Transport"
        incomplete_task.transport_regulatory_status = "Officially Confirmed Not Subject"
        incomplete_task.origin = "Algiers"
        incomplete_task.destination = "Oran"
        incomplete_task.transport_authority_reference = "DECISION-002"
        incomplete_task.transport_authority_decision_date = "2026-10-01"
        incomplete_task.transport_authority_evidence = None
        with self.assertRaises(frappe.ValidationError):
            OperationalTask._validate_transport_regulatory_applicability(
                incomplete_task
            )

        task = frappe.new_doc("Operational Task")
        task.task_type = "Transport"
        task.transport_kind = "Goods Transport"
        task.transport_basis = "Own-Account Transport"
        task.transport_regulatory_status = "Officially Confirmed Not Subject"
        task.origin = "Algiers"
        task.destination = "Oran"
        task.transport_authority_reference = "DECISION-002"
        task.transport_authority_decision_date = "2026-10-01"
        task.transport_authority_evidence = "/private/files/authority-decision.pdf"
        with (
            patch(
                "sotrama.tp.validation.validate_professional_transport_certificate"
            ) as validate_certificate,
            patch(
                "frappe.db.get_value",
                return_value=frappe._dict(name="FILE-AUTHORITY-002", is_remote_file=0),
            ),
            patch("frappe.has_permission", return_value=True),
        ):
            OperationalTask._validate_transport_regulatory_applicability(task)
        validate_certificate.assert_not_called()

        task.transport_authority_decision_date = "2099-01-01"
        with self.assertRaises(frappe.ValidationError):
            OperationalTask._validate_transport_regulatory_applicability(task)

    def test_authority_evidence_must_be_a_local_file_attached_to_the_task_field(self):
        from sotrama.tp.doctype.operational_task.operational_task import OperationalTask

        task = frappe.new_doc("Operational Task")
        task.task_type = "Transport"
        task.transport_kind = "Goods Transport"
        task.transport_basis = "Own-Account Transport"
        task.transport_regulatory_status = "Officially Confirmed Not Subject"
        task.origin = "Algiers"
        task.destination = "Oran"
        task.transport_authority_reference = "DECISION-003"
        task.transport_authority_decision_date = "2026-10-01"
        task.transport_authority_evidence = "/private/files/authority-decision.pdf"
        with (
            patch("frappe.db.get_value", return_value=None),
            self.assertRaises(frappe.ValidationError),
        ):
            OperationalTask._validate_transport_regulatory_applicability(task)

        with (
            patch(
                "frappe.db.get_value",
                return_value=frappe._dict(name="FILE-REMOTE", is_remote_file=1),
            ),
            self.assertRaises(frappe.ValidationError),
        ):
            OperationalTask._validate_transport_regulatory_applicability(task)

    def test_operational_task_driver_is_conditional_for_regulated_transport(self):
        driver_field = frappe.get_meta("Operational Task", cached=False).get_field(
            "driver"
        )
        self.assertEqual(driver_field.label, "Driver / Operator")
        self.assertFalse(driver_field.reqd)
        self.assertEqual(
            driver_field.mandatory_depends_on,
            "eval:doc.task_type == 'Transport' && doc.transport_regulatory_status == 'Regulated'",
        )
        task_js = (
            _sotrama_package_path() / "public" / "js" / "operational_task.js"
        ).read_text(encoding="utf-8")
        self.assertIn("docstatus: 1", task_js)


class TestFleetDriverIncidentCountLifecycle(IntegrationTestCase):
    """Prove the driver's incident count is workflow-owned on the real path.

    The replaced coverage built a ``new_doc`` and called
    ``FleetDriver._validate_system_managed_fields()`` directly, with a patched
    ``get_doc_before_save``, so a driver whose ``validate()`` stopped running
    the rule stayed green. These tests insert, save and submit real documents.
    """

    def setUp(self):
        self.company = _get_test_company()

    def _driver(self, **values):
        return frappe.get_doc(
            {
                "doctype": "Fleet Driver",
                "driver_name": f"Incident Count {uuid.uuid4().hex[:8]}",
                "company": self.company,
                "status": "Active",
                **values,
            }
        )

    def _submitted_vehicle(self):
        vehicle = frappe.get_doc(
            {
                "doctype": "Fleet Vehicle",
                "company": self.company,
                "license_plate": f"DRV-{uuid.uuid4().hex[:10].upper()}",
            }
        )
        vehicle.current_odometer = 0
        vehicle.current_engine_hours = 0
        vehicle.insert(ignore_permissions=True)
        vehicle.submit()
        return vehicle

    def test_a_new_driver_cannot_declare_incidents(self):
        with self.assertRaises(frappe.ValidationError) as raised:
            self._driver(total_incidents=3).insert(ignore_permissions=True)
        self.assertIn(
            "Total Incidents is calculated from submitted Breakdown Incidents.",
            str(raised.exception),
        )
        self.assertFalse(
            frappe.db.exists(
                "Fleet Driver", {"total_incidents": 3, "company": self.company}
            )
        )

    def test_a_saved_driver_cannot_change_the_incident_count(self):
        # A submitted Driver is already protected by Frappe's own guard for a
        # field that is not ``allow_on_submit``, so the controller rule is only
        # reachable while the Driver is still a draft.
        driver = self._driver()
        driver.insert(ignore_permissions=True)

        saved = frappe.get_doc("Fleet Driver", driver.name)
        saved.total_incidents = 1
        with self.assertRaises(frappe.ValidationError) as raised:
            saved.save(ignore_permissions=True)
        self.assertIn(
            "Total Incidents is calculated from submitted Breakdown Incidents.",
            str(raised.exception),
        )
        self.assertEqual(
            frappe.db.get_value("Fleet Driver", driver.name, "total_incidents"), 0
        )

    def test_a_submitted_breakdown_updates_the_count(self):
        vehicle = self._submitted_vehicle()
        driver = self._driver()
        driver.insert(ignore_permissions=True)
        driver.submit()

        incident = frappe.get_doc(
            {
                "doctype": "Breakdown Incident",
                "company": self.company,
                "vehicle": vehicle.name,
                "driver": driver.name,
                "incident_date": now_datetime(),
                "description": "Hydraulic hose burst on the return line.",
            }
        )
        incident.insert(ignore_permissions=True)
        incident.submit()

        self.assertEqual(
            frappe.db.get_value("Fleet Driver", driver.name, "total_incidents"), 1
        )


class TestBreakdownIncidentWorkflowFieldsLifecycle(IntegrationTestCase):
    """Prove the incident's workflow fields are refused by the real lifecycle.

    The replaced coverage called ``_validate_status_transition`` and
    ``_validate_system_managed_fields`` on a bare ``new_doc``, so an incident
    whose ``validate()`` stopped running either rule stayed green.
    """

    def setUp(self):
        self.company = _get_test_company()

    def _submitted_vehicle(self):
        vehicle = frappe.get_doc(
            {
                "doctype": "Fleet Vehicle",
                "company": self.company,
                "license_plate": f"BI-{uuid.uuid4().hex[:10].upper()}",
            }
        )
        vehicle.current_odometer = 0
        vehicle.current_engine_hours = 0
        vehicle.insert(ignore_permissions=True)
        vehicle.submit()
        return vehicle

    def _incident(self, vehicle, **values):
        return frappe.get_doc(
            {
                "doctype": "Breakdown Incident",
                "company": self.company,
                "vehicle": vehicle.name,
                "incident_date": now_datetime(),
                "description": "Hydraulic hose burst on the return line.",
                **values,
            }
        )

    def test_a_new_incident_cannot_declare_workflow_state(self):
        vehicle = self._submitted_vehicle()

        forged_status = self._incident(vehicle, previous_vehicle_status="Available")
        with self.assertRaises(frappe.ValidationError) as raised:
            forged_status.insert(ignore_permissions=True)
        self.assertIn(
            "Previous Vehicle Status and Linked Job Card are managed by the "
            "breakdown workflow.",
            str(raised.exception),
        )

        forged_resolution = self._incident(vehicle, resolution_notes="Forged resolution")
        with self.assertRaises(frappe.ValidationError) as raised:
            forged_resolution.insert(ignore_permissions=True)
        self.assertIn(
            "Resolution details can only be recorded when the incident is "
            "Resolved or Closed.",
            str(raised.exception),
        )

    def test_a_new_incident_cannot_forge_the_job_card_link(self):
        vehicle = self._submitted_vehicle()
        source = self._incident(vehicle)
        source.insert(ignore_permissions=True)
        source.submit()
        source.reload()
        self.assertTrue(source.linked_job_card)

        # The forged link points at a real job card, so link validation cannot be
        # the refusal: only the workflow rule can reject this insert.
        forged = self._incident(vehicle, linked_job_card=source.linked_job_card)
        with self.assertRaises(frappe.ValidationError) as raised:
            forged.insert(ignore_permissions=True)
        self.assertIn(
            "Previous Vehicle Status and Linked Job Card are managed by the "
            "breakdown workflow.",
            str(raised.exception),
        )
        self.assertEqual(
            frappe.db.count(
                "Breakdown Incident", {"linked_job_card": source.linked_job_card}
            ),
            1,
        )

    def test_a_saved_incident_cannot_change_the_previous_status(self):
        vehicle = self._submitted_vehicle()
        incident = self._incident(vehicle)
        incident.insert(ignore_permissions=True)

        saved = frappe.get_doc("Breakdown Incident", incident.name)
        saved.previous_vehicle_status = "Available"
        with self.assertRaises(frappe.ValidationError) as raised:
            saved.save(ignore_permissions=True)
        self.assertIn(
            "Previous Vehicle Status is managed by the breakdown workflow.",
            str(raised.exception),
        )
        self.assertFalse(
            frappe.db.get_value(
                "Breakdown Incident", incident.name, "previous_vehicle_status"
            )
        )

    def test_an_incident_without_workflow_state_saves_and_submits(self):
        vehicle = self._submitted_vehicle()
        incident = self._incident(vehicle)
        incident.insert(ignore_permissions=True)
        self.assertEqual(incident.status, "Reported")
        self.assertEqual(incident.company, self.company)

        incident.description = "Hydraulic hose burst on the pressure line."
        incident.save(ignore_permissions=True)
        incident.submit()
        incident.reload()

        self.assertEqual(incident.docstatus, 1)
        self.assertTrue(incident.linked_job_card)
        self.assertEqual(
            frappe.db.get_value("Fleet Vehicle", vehicle.name, "vehicle_status"),
            "Out of Service",
        )


class TestVehicleInspectionWorkflowFieldsLifecycle(IntegrationTestCase):
    """Prove the inspection's workflow fields are refused by the real lifecycle.

    The replaced coverage called ``_validate_system_managed_fields`` on a bare
    ``new_doc`` with a forged string link, so only the controller method was
    exercised and no real insert or save had to refuse anything.
    """

    def setUp(self):
        self.company = _get_test_company()

    def _submitted_vehicle(self):
        vehicle = frappe.get_doc(
            {
                "doctype": "Fleet Vehicle",
                "company": self.company,
                "license_plate": f"INSP-{uuid.uuid4().hex[:10].upper()}",
            }
        )
        vehicle.current_odometer = 0
        vehicle.current_engine_hours = 0
        vehicle.insert(ignore_permissions=True)
        vehicle.submit()
        return vehicle

    def _inspection(self, vehicle, **values):
        return frappe.get_doc(
            {
                "doctype": "Vehicle Inspection",
                "company": self.company,
                "vehicle": vehicle.name,
                "inspection_type": "Periodic",
                "inspection_date": getdate(now_datetime()),
                "inspection_items": [
                    {
                        "category": "Test check",
                        "item_details": "Test details",
                        "status": "Okay",
                    }
                ],
                **values,
            }
        )

    def _draft(self, vehicle):
        inspection = self._inspection(vehicle)
        inspection.insert(ignore_permissions=True)
        return frappe.get_doc("Vehicle Inspection", inspection.name)

    def _issue(self):
        return frappe.get_doc(
            {
                "doctype": "Issue",
                "subject": f"Sotrama inspection link {uuid.uuid4().hex[:8]}",
            }
        ).insert(ignore_permissions=True)

    def test_a_new_inspection_cannot_declare_workflow_state(self):
        vehicle = self._submitted_vehicle()

        forged_status = self._inspection(vehicle, previous_vehicle_status="Available")
        with self.assertRaises(frappe.ValidationError) as raised:
            forged_status.insert(ignore_permissions=True)
        self.assertIn(
            "Critical Defect Cleared By and Linked Issue are managed by the "
            "inspection workflow.",
            str(raised.exception),
        )

        forged_link = self._inspection(vehicle)
        forged_link.inspection_items[0].linked_issue = self._issue().name
        with self.assertRaises(frappe.ValidationError) as raised:
            forged_link.insert(ignore_permissions=True)
        self.assertIn(
            "Critical Defect Cleared By and Linked Issue are managed by the "
            "inspection workflow.",
            str(raised.exception),
        )

    def test_a_saved_inspection_cannot_change_the_previous_status(self):
        vehicle = self._submitted_vehicle()
        saved = self._draft(vehicle)

        saved.previous_vehicle_status = "Available"
        with self.assertRaises(frappe.ValidationError) as raised:
            saved.save(ignore_permissions=True)
        self.assertIn(
            "Previous Vehicle Status is managed by the inspection workflow and "
            "cannot be edited directly.",
            str(raised.exception),
        )
        self.assertFalse(
            frappe.db.get_value(
                "Vehicle Inspection", saved.name, "previous_vehicle_status"
            )
        )

    def test_a_saved_inspection_cannot_change_a_row_issue_link(self):
        vehicle = self._submitted_vehicle()
        saved = self._draft(vehicle)

        saved.inspection_items[0].linked_issue = self._issue().name
        with self.assertRaises(frappe.ValidationError) as raised:
            saved.save(ignore_permissions=True)
        self.assertIn(
            "Linked Issue is managed by the inspection workflow and cannot be "
            "edited directly.",
            str(raised.exception),
        )
        self.assertFalse(
            frappe.db.get_value(
                "Inspection Item", saved.inspection_items[0].name, "linked_issue"
            )
        )

    def test_a_completed_inspection_submits_with_workflow_state(self):
        vehicle = self._submitted_vehicle()
        saved = self._draft(vehicle)
        for row in saved.inspection_items:
            row.status = "Okay"
        saved.save(ignore_permissions=True)

        saved.submit()
        saved.reload()
        self.assertEqual(saved.docstatus, 1)
        self.assertEqual(saved.overall_status, "Pass")
        self.assertTrue(saved.previous_vehicle_status)


class TestFleetMaintenancePlanLifecycle(IntegrationTestCase):
    """Prove the plan's workflow-owned fields are refused by the real lifecycle.

    The replaced coverage built a ``new_doc`` and called
    ``FleetMaintenancePlan._validate_system_managed_fields()`` directly, which
    still passes when the controller stops running that rule. These tests insert
    and save real documents and read them back, so the guard has to stay wired
    into ``validate()`` to pass.
    """

    def setUp(self):
        self.company = _get_test_company()
        self.vehicle = frappe.get_doc(
            {
                "doctype": "Fleet Vehicle",
                "company": self.company,
                "license_plate": f"PLAN-{uuid.uuid4().hex[:10].upper()}",
                "vehicle_category": "Truck",
            }
        )
        self.vehicle.insert(ignore_permissions=True)
        self.vehicle.submit()
        self.job_type = frappe.get_doc(
            {
                "doctype": "Maintenance Job Type",
                "job_category": "General",
                "job_type_name": f"Plan Lifecycle {uuid.uuid4().hex[:8]}",
            }
        ).insert(ignore_permissions=True)

    def _plan(self, **values):
        return frappe.get_doc(
            {
                "doctype": "Fleet Maintenance Plan",
                "vehicle": self.vehicle.name,
                "job_type": self.job_type.name,
                "schedule_type": "Calendar",
                "interval_months": 6,
                "last_service_date": getdate(now_datetime()),
                **values,
            }
        )

    def test_a_new_plan_cannot_forge_the_next_schedule_link(self):
        linked = self._plan()
        linked.insert(ignore_permissions=True)

        forged = self._plan(next_schedule=linked.name)
        with self.assertRaises(frappe.ValidationError) as raised:
            forged.insert(ignore_permissions=True)
        self.assertIn(
            "Next Schedule and Last Service Job Card are managed by the maintenance workflow.",
            str(raised.exception),
        )
        self.assertFalse(
            frappe.db.exists("Fleet Maintenance Plan", {"next_schedule": linked.name})
        )

    def test_a_saved_plan_cannot_edit_the_engine_hour_readings(self):
        plan = self._plan(
            schedule_type="Operating Hours",
            interval_hours=250,
            last_service_engine_hours=1000,
        )
        plan.insert(ignore_permissions=True)
        self.assertEqual(plan.last_service_engine_hours, 1000)
        self.assertEqual(plan.next_due_engine_hours, 1250)

        saved = frappe.get_doc("Fleet Maintenance Plan", plan.name)
        saved.last_service_engine_hours = 1250
        saved.next_due_engine_hours = 1500
        with self.assertRaises(frappe.ValidationError) as raised:
            saved.save(ignore_permissions=True)
        self.assertIn(
            "Last Service Engine Hours is managed by the maintenance workflow.",
            str(raised.exception),
        )
        stored = frappe.get_doc("Fleet Maintenance Plan", plan.name)
        self.assertEqual(stored.last_service_engine_hours, 1000)
        self.assertEqual(stored.next_due_engine_hours, 1250)

    def test_a_valid_plan_submits_and_completes_into_a_successor(self):
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            update_fleet_maintenance_plan_status,
        )

        plan = self._plan(
            schedule_type="Operating Hours",
            interval_hours=250,
            last_service_engine_hours=1000,
        )
        plan.insert(ignore_permissions=True)
        plan.submit()
        self.assertEqual(plan.docstatus, 1)

        result = update_fleet_maintenance_plan_status(plan.name, "Completed")
        successor = frappe.get_doc("Fleet Maintenance Plan", result["next_schedule"])
        self.assertEqual(successor.docstatus, 1)
        self.assertEqual(successor.status, "Active")
        self.assertEqual(successor.last_service_engine_hours, 1000)
        self.assertEqual(successor.next_due_engine_hours, 1250)


class TestOperationalTaskDriverLifecycle(IntegrationTestCase):
    """Prove a task's driver is revalidated by the real submit lifecycle.

    The previous coverage patched ``get_doc_before_save`` and
    ``validate_active_driver`` and called ``OperationalTask._validate_vehicle``
    directly, so a submit path that stopped re-checking the driver would still
    pass. These tests patch nothing: they submit a real Vehicle and Driver, draft
    a completed task, and let the controller decide.
    """

    def setUp(self):
        self.company = _get_test_company()

    def _submitted_vehicle(self):
        vehicle = frappe.get_doc(
            {
                "doctype": "Fleet Vehicle",
                "company": self.company,
                "license_plate": f"OT-{uuid.uuid4().hex[:10].upper()}",
            }
        )
        vehicle.current_odometer = 0
        vehicle.current_engine_hours = 0
        vehicle.insert()
        vehicle.submit()
        # Submit snapshots both meters as opening readings dated now, and an
        # Operational Task needs an approved reading at its start. Backdate that
        # snapshot so the fixture keeps the real meter workflow.
        opening_readings = frappe.get_all(
            "Vehicle Meter Reading",
            filters={"vehicle": vehicle.name, "source_type": "Opening Reading"},
            fields=["name"],
        )
        self.assertEqual(len(opening_readings), 2)
        frappe.db.set_value(
            "Vehicle Meter Reading",
            {"vehicle": vehicle.name, "source_type": "Opening Reading"},
            "reading_datetime",
            add_to_date(now_datetime(), hours=-5),
            update_modified=False,
        )
        return vehicle

    def _submitted_driver(self):
        driver = frappe.get_doc(
            {
                "doctype": "Fleet Driver",
                "driver_name": f"Task Driver {uuid.uuid4().hex[:8]}",
                "company": self.company,
                "status": "Active",
            }
        )
        driver.insert(ignore_permissions=True)
        driver.submit()
        return driver

    def _completed_task(self, vehicle, driver):
        now = now_datetime()
        return frappe.get_doc(
            {
                "doctype": "Operational Task",
                "company": self.company,
                "vehicle": vehicle.name,
                "driver": driver.name,
                "task_type": "Earthmoving",
                "task_date": getdate(now),
                "status": "Completed",
                "start_date": add_to_date(now, hours=-3),
                "end_date": add_to_date(now, hours=-1),
                "end_odometer": 10,
                "end_engine_hours": 1,
                "service_performed": "Moved 400 cubic metres of spoil.",
                "requester_name": "Test Requester",
                "requester_function": "Site Supervisor",
                "logistics_operation_type": "Handling",
                "service_done": "Yes",
            }
        )

    def test_submit_refuses_a_driver_suspended_after_drafting(self):
        vehicle = self._submitted_vehicle()
        driver = self._submitted_driver()
        task = self._completed_task(vehicle, driver)
        task.insert()
        self.assertEqual(task.docstatus, 0)

        frappe.db.set_value("Fleet Driver", driver.name, "status", "Suspended")
        with self.assertRaises(frappe.ValidationError) as raised:
            task.submit()
        self.assertIn(
            f"Driver {driver.name} must be a submitted, Active Driver before assignment.",
            str(raised.exception),
        )
        self.assertEqual(
            frappe.db.get_value("Operational Task", task.name, "docstatus"), 0
        )

    def test_valid_task_saves_and_submits(self):
        vehicle = self._submitted_vehicle()
        driver = self._submitted_driver()
        task = self._completed_task(vehicle, driver)

        task.insert()
        self.assertEqual(task.docstatus, 0)
        task.submit()
        self.assertEqual(task.docstatus, 1)
        self.assertEqual(
            frappe.db.get_value("Operational Task", task.name, "docstatus"), 1
        )


class TestFleetVehicleCompanyLinkLifecycle(IntegrationTestCase):
    """Prove the company-scoped link rules through the real save lifecycle.

    Every check here inserts or saves a real Fleet Vehicle. Nothing patches
    ``validate``, ``_validate_company_links`` or any other validator, so a
    controller that stops running the rule fails here instead of only in the
    source-contract check.
    """

    def setUp(self):
        self.company = _get_test_company()
        base = frappe.db.get_value(
            "Company", self.company, ["country", "default_currency"], as_dict=True
        )
        self.country = base.country
        self.currency = base.default_currency
        self.other_company = self._make_company()

    def _make_company(self):
        """Create a second real Company with the links ERPNext sets up for it."""
        suffix = uuid.uuid4().hex[:6].upper()
        company = frappe.get_doc(
            {
                "doctype": "Company",
                "company_name": f"Sotrama Link Check {suffix}",
                "abbr": f"L{suffix[:3]}",
                "default_currency": self.currency,
                "country": self.country,
                "create_chart_of_accounts_based_on": "Standard Template",
            }
        )
        company.insert(ignore_permissions=True)
        return company.name

    def _company_link(self, doctype, company, **filters):
        names = frappe.get_all(
            doctype, filters={"company": company, **filters}, fields=["name"], limit=1
        )
        self.assertTrue(names, f"No {doctype} fixture exists for {company}")
        return names[0].name

    def _draft_vehicle(self, **values):
        return frappe.get_doc(
            {
                "doctype": "Fleet Vehicle",
                "company": self.company,
                "license_plate": f"LC-{uuid.uuid4().hex[:10].upper()}",
                **values,
            }
        )

    def _submitted_driver(self, company):
        driver = frappe.get_doc(
            {
                "doctype": "Fleet Driver",
                "driver_name": f"Link Check {uuid.uuid4().hex[:8]}",
                "company": company,
                "status": "Active",
            }
        )
        driver.insert(ignore_permissions=True)
        driver.submit()
        return driver

    def test_vehicle_insert_refuses_links_from_another_company(self):
        other = {
            "parts_warehouse": (
                self._company_link("Warehouse", self.other_company, is_group=0),
                "Parts Warehouse must belong to the Vehicle Company.",
            ),
            "cost_center": (
                self._company_link("Cost Center", self.other_company, is_group=0),
                "Cost Center must belong to the Vehicle Company.",
            ),
            "department": (
                self._company_link("Department", self.other_company),
                "Department must belong to the Vehicle Company.",
            ),
            "primary_driver": (
                self._submitted_driver(self.other_company).name,
                "Primary Driver must belong to the Vehicle Company.",
            ),
        }
        for fieldname, (value, message) in other.items():
            with self.subTest(fieldname=fieldname):
                vehicle = self._draft_vehicle(**{fieldname: value})
                with self.assertRaises(frappe.ValidationError) as raised:
                    vehicle.insert()
                self.assertIn(message, str(raised.exception))

    def test_vehicle_insert_refuses_a_disabled_link(self):
        department = self._company_link("Department", self.company)
        warehouse = self._company_link("Warehouse", self.company, is_group=0)
        frappe.db.set_value("Department", department, "disabled", 1)
        frappe.db.set_value("Warehouse", warehouse, "disabled", 1)

        for values, message in (
            ({"department": department}, "Department must be an enabled Department."),
            (
                {"parts_warehouse": warehouse},
                "Parts Warehouse must be an enabled leaf Warehouse.",
            ),
        ):
            with self.subTest(values=values):
                vehicle = self._draft_vehicle(**values)
                with self.assertRaises(frappe.ValidationError) as raised:
                    vehicle.insert()
                self.assertIn(message, str(raised.exception))

    def test_vehicle_saves_with_own_links_and_revalidates_the_driver_on_resave(self):
        driver = self._submitted_driver(self.company)
        vehicle = self._draft_vehicle(
            parts_warehouse=self._company_link("Warehouse", self.company, is_group=0),
            cost_center=self._company_link("Cost Center", self.company, is_group=0),
            department=self._company_link("Department", self.company),
            primary_driver=driver.name,
        )
        vehicle.insert()
        self.assertEqual(vehicle.docstatus, 0)

        frappe.db.set_value("Fleet Driver", driver.name, "status", "Suspended")
        with self.assertRaises(frappe.ValidationError) as raised:
            vehicle.save()
        self.assertIn(
            f"Driver {driver.name} must be a submitted, Active Driver before assignment.",
            str(raised.exception),
        )

        frappe.db.set_value("Fleet Driver", driver.name, "status", "Active")
        # The refused save bumped the in-memory ``modified``; reload before retrying.
        vehicle.reload()
        vehicle.save()
        self.assertTrue(frappe.db.exists("Fleet Vehicle", vehicle.name))

    def test_submitted_vehicle_revalidates_primary_driver_changes(self):
        original_driver = self._submitted_driver(self.company)
        inactive_driver = self._submitted_driver(self.company)
        other_company_driver = self._submitted_driver(self.other_company)
        vehicle = self._draft_vehicle(primary_driver=original_driver.name)
        vehicle.insert()
        vehicle.submit()

        frappe.db.set_value("Fleet Driver", inactive_driver.name, "status", "Suspended")
        vehicle.primary_driver = inactive_driver.name
        with self.assertRaisesRegex(
            frappe.ValidationError,
            f"Driver {inactive_driver.name} must be a submitted, Active Driver",
        ):
            vehicle.save()

        vehicle.reload()
        vehicle.primary_driver = other_company_driver.name
        with self.assertRaisesRegex(
            frappe.ValidationError,
            "Primary Driver must belong to the Vehicle Company",
        ):
            vehicle.save()


class TestFleetPermissionsIntegration(IntegrationTestCase):
    """Domain-focused integration coverage extracted from the former setup monolith."""

    def test_company_classification_company_link_uses_user_permission_scoped_lookup(
        self,
    ):
        source = (
            _sotrama_package_path() / "public" / "js" / "company_classification.js"
        ).read_text(encoding="utf-8")
        self.assertIn("frm.set_query('company'", source)
        self.assertIn(
            "sotrama.tp.settings.search_company_classification_companies", source
        )

        from sotrama.tp.settings import search_company_classification_companies

        with (
            patch("sotrama.tp.settings.frappe.has_permission") as has_permission,
            patch(
                "frappe.permissions.get_user_permissions",
                return_value={
                    "Company": [
                        {"doc": "SOTRAMA", "applicable_for": "Company Classification"},
                        {"doc": "SOTRAMA-QUARRY", "applicable_for": "Fleet Vehicle"},
                    ]
                },
            ),
            patch(
                "frappe.permissions.get_allowed_docs_for_doctype",
                return_value=["SOTRAMA"],
            ) as get_allowed,
            patch(
                "sotrama.tp.settings.frappe.get_all",
                return_value=[frappe._dict(name="SOTRAMA")],
            ) as get_all,
        ):
            result = search_company_classification_companies(
                "Company", "SOT", "name", 0, 20
            )

        has_permission.assert_called_once_with(
            "Company Classification", "read", throw=True
        )
        get_allowed.assert_called_once_with(
            [
                {"doc": "SOTRAMA", "applicable_for": "Company Classification"},
                {"doc": "SOTRAMA-QUARRY", "applicable_for": "Fleet Vehicle"},
            ],
            "Company Classification",
        )
        get_all.assert_called_once_with(
            "Company",
            fields=["name"],
            filters=[
                ["name", "like", "%SOT%"],
                ["name", "in", ["SOTRAMA"]],
            ],
            order_by="name asc",
            offset=0,
            limit=20,
        )
        self.assertEqual(result, [["SOTRAMA"]])

    def test_vehicle_and_driver_company_links_use_their_user_permission_scopes(self):
        package_path = _sotrama_package_path()
        vehicle_source = (package_path / "public" / "js" / "vehicle.js").read_text(
            encoding="utf-8"
        )
        driver_source = (package_path / "public" / "js" / "driver.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("search_vehicle_companies", vehicle_source)
        self.assertIn("search_driver_companies", driver_source)

        from sotrama.tp.settings import (
            search_driver_companies,
            search_vehicle_companies,
        )

        company_permissions = [
            {"doc": "SOTRAMA", "applicable_for": "Fleet Vehicle"},
            {"doc": "SOTRAMA-QUARRY", "applicable_for": "Fleet Driver"},
        ]
        for doctype, query in (
            ("Fleet Vehicle", search_vehicle_companies),
            ("Fleet Driver", search_driver_companies),
        ):
            with self.subTest(doctype=doctype):
                expected_company = (
                    "SOTRAMA" if doctype == "Fleet Vehicle" else "SOTRAMA-QUARRY"
                )
                with (
                    patch(
                        "sotrama.tp.settings.frappe.has_permission"
                    ) as has_permission,
                    patch(
                        "frappe.permissions.get_user_permissions",
                        return_value={"Company": company_permissions},
                    ),
                    patch(
                        "frappe.permissions.get_allowed_docs_for_doctype",
                        return_value=[
                            "SOTRAMA" if doctype == "Fleet Vehicle" else "SOTRAMA-QUARRY"
                        ],
                    ) as get_allowed,
                    patch(
                        "sotrama.tp.settings.frappe.get_all",
                        return_value=[frappe._dict(name=expected_company)],
                    ) as get_all,
                ):
                    result = query("Company", "SOT", "name", 0, 20)

                has_permission.assert_called_once_with(doctype, "read", throw=True)
                get_allowed.assert_called_once_with(company_permissions, doctype)
                self.assertEqual(
                    get_all.call_args.kwargs["filters"][1][2], [expected_company]
                )
                self.assertEqual(result, [[expected_company]])

    def test_fleet_list_views_keep_hr_only_and_valuation_fields_out_of_shared_lists(
        self,
    ):
        package_path = _sotrama_package_path()
        vehicle = json.loads(
            (package_path / "tp" / "doctype" / "fleet_vehicle" / "fleet_vehicle.json").read_text(
                encoding="utf-8"
            )
        )
        driver = json.loads(
            (package_path / "tp" / "doctype" / "fleet_driver" / "fleet_driver.json").read_text(
                encoding="utf-8"
            )
        )
        vehicle_list_fields = {
            field["fieldname"]
            for field in vehicle["fields"]
            if field.get("in_list_view")
        }
        driver_list_fields = {
            field["fieldname"]
            for field in driver["fields"]
            if field.get("in_list_view")
        }
        self.assertTrue(
            {"company", "current_odometer", "vehicle_status"}.issubset(
                vehicle_list_fields
            )
        )
        self.assertFalse(
            {"acquisition_date", "acquisition_value"}.intersection(vehicle_list_fields)
        )
        self.assertTrue(
            {
                "driver_name",
                "company",
                "license_class",
                "license_expiry",
                "status",
            }.issubset(driver_list_fields)
        )
        self.assertFalse(
            {"license_number", "safety_training_expiry", "hire_date"}.intersection(
                driver_list_fields
            )
        )

    def test_fleet_roles_exist(self):
        for role in ("Fleet Manager", "Workshop", "Driver"):
            self.assertTrue(frappe.db.exists("Role", role), f"Missing role: {role}")

    def test_workshop_permissions_follow_least_privilege(self):
        for doctype in (
            "Fleet Vehicle",
            "Fleet Driver",
            "Vehicle Meter Reading",
            "Operational Task",
            "Fleet Maintenance Plan",
            "Fleet Logistics Plan",
            "Maintenance Job Type",
            "Vehicle Make",
            "Vehicle Model",
        ):
            permissions = [
                row
                for row in frappe.get_meta(doctype, cached=False).permissions
                if row.role == "Workshop" and row.permlevel == 0
            ]
            self.assertTrue(
                permissions, f"Workshop has no explicit {doctype} permission"
            )
            self.assertTrue(
                permissions[0].read, f"Workshop must retain read access to {doctype}"
            )
            for action in ("write", "create", "delete", "submit", "cancel", "amend"):
                self.assertFalse(
                    getattr(permissions[0], action, 0),
                    f"Workshop must not have {action} on {doctype}",
                )

        for doctype in (
            "Maintenance Job Card",
            "Vehicle Inspection",
            "Breakdown Incident",
        ):
            workshop = next(
                row
                for row in frappe.get_meta(doctype, cached=False).permissions
                if row.role == "Workshop" and row.permlevel == 0
            )
            self.assertTrue(workshop.write)
            self.assertTrue(workshop.create)
            self.assertTrue(workshop.submit)
            self.assertFalse(workshop.cancel, f"Workshop must not cancel {doctype}")

    def test_sensitive_fleet_fields_have_explicit_permission_levels(self):
        vehicle_meta = frappe.get_meta("Fleet Vehicle", cached=False)
        for fieldname in (
            "acquisition_date",
            "acquisition_value",
            "current_value",
            "depreciation_rate",
            "salvage_value",
            "insurance_value",
            "asset",
        ):
            self.assertEqual(vehicle_meta.get_field(fieldname).permlevel, 1)

        driver_meta = frappe.get_meta("Fleet Driver", cached=False)
        self.assertEqual(driver_meta.get_field("employee").permlevel, 3)
        self.assertFalse(driver_meta.get_field("employee").in_list_view)
        for fieldname in ("phone", "email"):
            self.assertEqual(driver_meta.get_field(fieldname).permlevel, 2)
        for fieldname in (
            "address",
            "hire_date",
            "license_number",
            "license_issue_date",
            "medical_expiry",
            "safety_training_expiry",
            "professional_certificate",
            "professional_certificate_number",
            "compliance_records",
            "date_of_birth",
            "national_id",
        ):
            self.assertEqual(driver_meta.get_field(fieldname).permlevel, 1)
        for fieldname in (
            "license_class",
            "license_expiry",
            "total_incidents",
            "notes",
        ):
            self.assertEqual(driver_meta.get_field(fieldname).permlevel, 2)

        fleet_level_one = [
            row
            for row in driver_meta.permissions
            if row.role == "Fleet Manager" and row.permlevel == 1
        ]
        self.assertFalse(
            fleet_level_one, "Fleet Manager must not inherit HR-only level-1 fields"
        )
        fleet_level_two = [
            row
            for row in driver_meta.permissions
            if row.role == "Fleet Manager" and row.permlevel == 2
        ]
        self.assertTrue(fleet_level_two)
        self.assertFalse(
            [
                row
                for row in driver_meta.permissions
                if row.role == "Fleet Manager" and row.permlevel == 3
            ]
        )
        self.assertFalse(
            [
                row
                for row in driver_meta.permissions
                if row.role == "Workshop" and row.permlevel > 0
            ]
        )
        hr_level_two = [
            row
            for row in driver_meta.permissions
            if row.role == "HR Manager" and row.permlevel == 2
        ]
        self.assertTrue(hr_level_two)
        self.assertTrue(hr_level_two[0].read)
        self.assertTrue(hr_level_two[0].write)

        inspection_item = frappe.get_meta("Inspection Item", cached=False)
        self.assertEqual(inspection_item.get_field("is_safety_critical").permlevel, 1)

    def test_operational_task_supervisor_must_be_active_and_match_company(self):
        from sotrama.tp.doctype.operational_task.operational_task import OperationalTask

        task = frappe.new_doc("Operational Task")
        task.company = "SOTRAMA-TEST-COMPANY"
        task.supervisor = "EMP-TEST-001"
        module = "sotrama.tp.doctype.operational_task.operational_task"
        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card._validate_workshop_employee_lookup_access"
            ) as employee_lookup,
            patch(
                f"{module}.frappe.db.get_value",
                return_value=None,
            ) as employee_get_value,
            self.assertRaises(frappe.ValidationError),
        ):
            OperationalTask._validate_supervisor(task)
        employee_lookup.assert_called_once_with(
            "SOTRAMA-TEST-COMPANY", "Operational Task"
        )
        employee_get_value.assert_called_once_with(
            "Employee",
            {"name": "EMP-TEST-001", "company": "SOTRAMA-TEST-COMPANY"},
            ["company", "status"],
            as_dict=True,
        )

        with (
            patch(
                "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card._validate_workshop_employee_lookup_access"
            ) as employee_lookup,
            patch(
                f"{module}.frappe.db.get_value",
                return_value=frappe._dict(
                    company="SOTRAMA-TEST-COMPANY", status="Inactive"
                ),
            ),
            self.assertRaises(frappe.ValidationError),
        ):
            OperationalTask._validate_supervisor(task)
        employee_lookup.assert_called_once_with(
            "SOTRAMA-TEST-COMPANY", "Operational Task"
        )

    def test_submitted_vehicle_and_driver_company_ownership_is_immutable(self):
        """Both Fleet masters keep their own submitted-Company message.

        The rule is shared, but the guidance it shows is DocType-specific, so
        the invariant is checked through each controller's own entry point.
        """
        from sotrama.tp.doctype.fleet_driver.fleet_driver import FleetDriver as Driver
        from sotrama.tp.doctype.fleet_vehicle.fleet_vehicle import FleetVehicle as Vehicle

        controllers = (
            (Vehicle, "Fleet Vehicle", "Vehicle Company cannot be changed"),
            (Driver, "Fleet Driver", "Driver Company cannot be changed"),
        )
        for controller, doctype, message in controllers:
            for previous, should_reject in (
                (frappe._dict(docstatus=1, company="COMPANY-A"), True),
                (frappe._dict(docstatus=1, company="COMPANY-B"), False),
                (frappe._dict(docstatus=0, company="COMPANY-A"), False),
                (None, False),
            ):
                doc = frappe.new_doc(doctype)
                doc.company = "COMPANY-B"
                with patch.object(
                    doc, "get_doc_before_save", return_value=previous
                ), self.subTest(
                    doctype=doctype, previous=previous, rejected=should_reject
                ):
                    if should_reject:
                        with self.assertRaises(frappe.ValidationError) as raised:
                            controller._validate_company_ownership(doc)
                        self.assertIn(message, str(raised.exception))
                    else:
                        controller._validate_company_ownership(doc)

        vehicle = frappe.new_doc("Fleet Vehicle")
        vehicle.company = "COMPANY-B"
        with patch(
            "sotrama.tp.validation.get_open_vehicle_safety_holds",
            return_value={"breakdown": None, "critical_inspection": None},
        ):
            Vehicle._validate_safety_hold(vehicle)

    def test_submitted_fleet_status_transitions_are_enforced_server_side(self):
        from sotrama.tp.doctype.breakdown_incident.breakdown_incident import (
            BreakdownIncident,
        )
        from sotrama.tp.doctype.fleet_driver.fleet_driver import FleetDriver as Driver
        from sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan import (
            FleetMaintenancePlan,
        )

        driver = frappe.new_doc("Fleet Driver")
        driver.status = "Active"
        with (
            patch.object(
                driver,
                "get_doc_before_save",
                return_value=frappe._dict(docstatus=1, status="Terminated"),
            ),
            self.assertRaises(frappe.ValidationError),
        ):
            Driver._validate_status_transition(driver)

        incident = frappe.new_doc("Breakdown Incident")
        incident.status = "Closed"
        with (
            patch.object(
                incident,
                "get_doc_before_save",
                return_value=frappe._dict(docstatus=1, status="Reported"),
            ),
            self.assertRaises(frappe.ValidationError),
        ):
            BreakdownIncident._validate_status_transition(incident)

        schedule = frappe.new_doc("Fleet Maintenance Plan")
        schedule.status = "Active"
        with (
            patch.object(
                schedule,
                "get_doc_before_save",
                return_value=frappe._dict(docstatus=1, status="Completed"),
            ),
            self.assertRaises(frappe.ValidationError),
        ):
            _call_controller_method(
                FleetMaintenancePlan, "_validate_status_transition", schedule
            )

    def test_submitted_fleet_records_are_preserved_for_audit(self):
        from sotrama.tp.validation import prevent_submitted_fleet_record_deletion

        submitted = frappe._dict(docstatus=1)
        with self.assertRaises(frappe.ValidationError):
            prevent_submitted_fleet_record_deletion(submitted)
        cancelled = frappe._dict(docstatus=2)
        with self.assertRaises(frappe.ValidationError):
            prevent_submitted_fleet_record_deletion(cancelled)
        draft = frappe._dict(docstatus=0)
        prevent_submitted_fleet_record_deletion(draft)

    def test_fleet_workspace_links_match_role_permissions(self):
        fleet = frappe.get_doc("Workspace", "Sotrama Fleet")
        fleet_roles = {row.role for row in fleet.roles}
        self.assertNotIn("HR Manager", fleet_roles)
        self.assertNotIn("Fleet Cost Analysis", {row.link_to for row in fleet.links})
        expiry_roles = {
            row.role
            for row in frappe.get_doc("Report", "Upcoming Document Expiries").roles
        }
        self.assertIn("Workshop", expiry_roles)

        manager_workspace = frappe.get_doc("Workspace", "Fleet Management Reports")
        self.assertEqual(
            {row.role for row in manager_workspace.roles},
            {"Fleet Manager", "System Manager"},
        )
        self.assertIn(
            "Fleet Cost Analysis", {row.link_to for row in manager_workspace.links}
        )
        self.assertNotIn(
            "Company Classification", {row.link_to for row in manager_workspace.links}
        )
        sidebar = frappe.get_doc("Sidebar", "TP")
        self.assertNotIn("Fleet Cost Analysis", {row.link_to for row in sidebar.items})
        self.assertNotIn(
            "Upcoming Document Expiries", {row.link_to for row in sidebar.items}
        )
        self.assertNotIn(
            "Company Classification", {row.link_to for row in sidebar.items}
        )
        self.assertNotIn("TP Settings", {row.link_to for row in sidebar.items})

        parent = frappe.get_doc("Workspace", "Sotrama")
        self.assertNotIn("Sotrama Fleet", {row.link_to for row in parent.links})
        dock = frappe.get_doc("Dock", {"app": "sotrama", "standard": 1})
        self.assertIn("Sotrama Fleet", {row.link_to for row in dock.items})

    def test_dock_workspace_entries_are_gated_by_workspace_permissions(self):
        from frappe.desk.doctype.dock.dock import is_reachable

        fleet_user_workspaces = {"Sotrama", "Sotrama Fleet"}
        with patch(
            "frappe.desk.doctype.dock.dock.permitted_workspaces",
            return_value=fleet_user_workspaces,
        ):
            self.assertTrue(
                is_reachable({"link_type": "Workspace", "link_to": "Sotrama Fleet"})
            )
            self.assertFalse(
                is_reachable(
                    {"link_type": "Workspace", "link_to": "Algerian Localization"}
                )
            )

        accounting_user_workspaces = {"Sotrama"}
        with patch(
            "frappe.desk.doctype.dock.dock.permitted_workspaces",
            return_value=accounting_user_workspaces,
        ):
            self.assertFalse(
                is_reachable({"link_type": "Workspace", "link_to": "Sotrama Fleet"})
            )
            self.assertFalse(
                is_reachable(
                    {"link_type": "Workspace", "link_to": "Algerian Localization"}
                )
            )

    def test_tp_sidebar_and_parent_workspace_links_are_filtered_by_frappe_permissions(
        self,
    ):
        from frappe.desk.utils import is_item_allowed

        hr_context = frappe._dict(
            allowed_workspaces=["Sotrama"],
            can_read=["Fleet Driver", "TP Settings"],
            restricted_doctypes=["Fleet Driver", "TP Settings"],
            allowed_pages={},
            restricted_pages=[],
            allowed_reports={},
            allowed_dashboards={},
        )
        with (
            patch.dict(frappe.session, {"user": "hr@example.invalid"}),
            patch(
                "frappe.has_permission",
                side_effect=lambda doctype: doctype in {"Fleet Driver", "TP Settings"},
            ),
        ):
            self.assertTrue(is_item_allowed("Fleet Driver", "DocType", hr_context))
            self.assertTrue(is_item_allowed("TP Settings", "DocType", hr_context))
            self.assertFalse(is_item_allowed("Fleet Vehicle", "DocType", hr_context))
            self.assertFalse(is_item_allowed("Sotrama Fleet", "Workspace", hr_context))
            self.assertFalse(
                is_item_allowed("Algerian Localization", "Workspace", hr_context)
            )

        accounts_context = frappe._dict(
            allowed_workspaces=["Sotrama"],
            can_read=[],
            restricted_doctypes=[],
            allowed_pages={},
            restricted_pages=[],
            allowed_reports={},
            allowed_dashboards={},
        )
        with (
            patch.dict(frappe.session, {"user": "accounts@example.invalid"}),
            patch("frappe.has_permission", return_value=False),
        ):
            self.assertFalse(is_item_allowed("Fleet Driver", "DocType", accounts_context))
            self.assertFalse(
                is_item_allowed("TP Settings", "DocType", accounts_context)
            )
            self.assertFalse(
                is_item_allowed("Algerian Localization", "Workspace", accounts_context)
            )

    def test_company_defaults_api_respects_company_user_permissions(self):
        from sotrama.tp import settings

        with (
            patch.object(settings.frappe, "has_permission"),
            patch(
                "sotrama.tp.settings.validate_company_access",
                side_effect=frappe.PermissionError,
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            settings.get_tp_company_defaults("OTHER-COMPANY")

        with (
            patch.object(settings.frappe, "has_permission"),
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
            patch.object(
                settings,
                "get_tp_company_setting",
                side_effect=lambda company, fieldname, applicable_for, **kwargs: (
                    fieldname
                ),
            ),
            patch("sotrama.tp.settings.frappe.db.get_value", return_value="SOTRAMA"),
        ):
            result = settings.get_tp_company_defaults("SOTRAMA")
        self.assertEqual(result["default_parts_warehouse"], "default_parts_warehouse")
        self.assertEqual(validate_company.call_count, 4)
        validate_company.assert_any_call("SOTRAMA", "Fleet Vehicle")

    def test_primary_company_api_enforces_the_requested_company_scope(self):
        from sotrama.tp import settings

        with (
            patch.object(settings.frappe, "has_permission"),
            patch.object(settings, "get_tp_setting", return_value="OTHER-COMPANY"),
            patch(
                "sotrama.tp.settings.validate_company_access",
                side_effect=frappe.PermissionError,
            ) as validate_company,
            self.assertRaises(frappe.PermissionError),
        ):
            settings.get_tp_default_company("Fleet Vehicle")
        validate_company.assert_called_once_with("OTHER-COMPANY", "Fleet Vehicle")

    def test_primary_company_api_returns_only_for_supported_create_contexts(self):
        from sotrama.tp import settings

        with (
            patch.object(settings.frappe, "has_permission"),
            patch.object(settings, "get_tp_setting", return_value="COMPANY-A"),
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
        ):
            self.assertEqual(settings.get_tp_default_company("Fleet Vehicle"), "COMPANY-A")
        validate_company.assert_called_once_with("COMPANY-A", "Fleet Vehicle")

        with (
            patch.object(settings.frappe, "has_permission"),
            patch.object(settings, "get_tp_setting", return_value="COMPANY-A"),
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
        ):
            self.assertEqual(settings.get_tp_default_company("Fleet Driver"), "COMPANY-A")
        validate_company.assert_called_once_with("COMPANY-A", "Fleet Driver")

        with self.assertRaises(frappe.PermissionError):
            settings.get_tp_default_company("TP Settings")

    def test_company_default_projection_rejects_wrong_missing_or_unscoped_targets(self):
        from sotrama.tp.settings import _get_accessible_company_default

        with (
            patch(
                "sotrama.tp.settings.get_tp_company_setting",
                return_value="COST-CENTER-B",
            ),
            patch("sotrama.tp.settings.frappe.has_permission", return_value=True),
            patch("sotrama.tp.settings.frappe.db.get_value", return_value="COMPANY-B"),
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
        ):
            self.assertIsNone(
                _get_accessible_company_default(
                    "COMPANY-A", "default_cost_center", "Cost Center"
                )
            )
        validate_company.assert_not_called()

        with (
            patch(
                "sotrama.tp.settings.get_tp_company_setting",
                return_value="COST-CENTER-A",
            ),
            patch("sotrama.tp.settings.frappe.has_permission", return_value=True),
            patch("sotrama.tp.settings.frappe.db.get_value", return_value=None),
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
        ):
            self.assertIsNone(
                _get_accessible_company_default(
                    "COMPANY-A", "default_cost_center", "Cost Center"
                )
            )
        validate_company.assert_not_called()

        with (
            patch(
                "sotrama.tp.settings.get_tp_company_setting",
                return_value="COST-CENTER-A",
            ),
            patch("sotrama.tp.settings.frappe.has_permission", return_value=True),
            patch("sotrama.tp.settings.frappe.db.get_value", return_value="COMPANY-A"),
            patch(
                "sotrama.tp.settings.validate_company_access",
                side_effect=frappe.PermissionError,
            ),
        ):
            self.assertIsNone(
                _get_accessible_company_default(
                    "COMPANY-A", "default_cost_center", "Cost Center"
                )
            )

    def test_company_setting_lookup_checks_context_and_only_uses_primary_fallback(self):
        from sotrama.tp.settings import get_tp_company_setting

        with (
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
            patch("sotrama.tp.settings.frappe.db.exists", return_value=True),
            patch(
                "sotrama.tp.settings.frappe.db.get_value", return_value="COST-CENTER-A"
            ) as get_value,
        ):
            result = get_tp_company_setting(
                "COMPANY-A", "default_cost_center", "Maintenance Job Card"
            )
        self.assertEqual(result, "COST-CENTER-A")
        validate_company.assert_called_once_with("COMPANY-A", "Maintenance Job Card")
        self.assertEqual(
            get_value.call_args.args[1],
            {
                "parent": "TP Settings",
                "parenttype": "TP Settings",
                "parentfield": "company_defaults",
                "company": "COMPANY-A",
                "active": 1,
            },
        )
        self.assertEqual(get_value.call_args.args[2], "default_cost_center")

    def test_company_defaults_projection_requires_the_target_doctype_create_permission(
        self,
    ):
        from sotrama.tp import settings

        with (
            patch.object(
                settings.frappe,
                "has_permission",
                side_effect=[None, frappe.PermissionError],
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            settings.get_tp_company_defaults("SOTRAMA")

        with (
            patch.object(
                settings.frappe,
                "has_permission",
                side_effect=[None, frappe.PermissionError],
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            settings.get_tp_default_company("Company Classification")

    def test_company_defaults_projection_omits_unreadable_link_targets(self):
        from sotrama.tp import settings

        with (
            patch.object(
                settings.frappe,
                "has_permission",
                side_effect=[True, True, True, True, True],
            ),
            patch.object(
                settings,
                "get_tp_company_setting",
                side_effect=lambda company, fieldname, applicable_for, **kwargs: (
                    fieldname
                ),
            ),
            patch("sotrama.tp.settings.frappe.db.get_value", return_value="SOTRAMA"),
            patch("sotrama.tp.settings.validate_company_access") as validate_company,
        ):
            result = settings.get_tp_company_defaults("SOTRAMA")

        self.assertNotIn("default_company_classification", result)
        self.assertEqual(result["default_department"], "default_department")
        self.assertEqual(result["default_cost_center"], "default_cost_center")
        self.assertEqual(result["default_parts_warehouse"], "default_parts_warehouse")
        self.assertEqual(validate_company.call_count, 4)

    def test_validate_company_access_uses_user_permissions_without_company_read_permission(
        self,
    ):
        from sotrama.tp.settings import validate_company_access

        with (
            patch("sotrama.tp.settings.frappe.db.exists", return_value=True),
            patch(
                "frappe.permissions.get_user_permissions",
                return_value={
                    "Company": [
                        frappe._dict(doc="ALLOWED-COMPANY", applicable_for="Fleet Vehicle")
                    ]
                },
            ),
            patch(
                "frappe.has_permission",
                side_effect=AssertionError(
                    "Company read permission must not be required"
                ),
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            validate_company_access("OTHER-COMPANY", "Fleet Vehicle")

    def test_company_user_permission_applicable_for_scope_matches_frappe(self):
        from sotrama.tp.settings import validate_company_access

        scoped_permission = frappe._dict(
            doc="VEHICLE-COMPANY", applicable_for="Fleet Vehicle"
        )
        with (
            patch("sotrama.tp.settings.frappe.db.exists", return_value=True),
            patch(
                "frappe.permissions.get_user_permissions",
                return_value={"Company": [scoped_permission]},
            ),
        ):
            validate_company_access("OTHER-COMPANY", "Fleet Driver")

        with (
            patch("sotrama.tp.settings.frappe.db.exists", return_value=True),
            patch(
                "frappe.permissions.get_user_permissions",
                return_value={"Company": [scoped_permission]},
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            validate_company_access("OTHER-COMPANY", "Fleet Vehicle")

    def test_validate_company_access_general_permission_excludes_company(self):
        """General Company permission (no applicable_for) that excludes company raises PermissionError."""
        from sotrama.tp.settings import validate_company_access

        with (
            patch("sotrama.tp.settings.frappe.db.exists", return_value=True),
            patch(
                "frappe.permissions.get_user_permissions",
                return_value={
                    "Company": [
                        frappe._dict(doc="ALLOWED-COMPANY", applicable_for=None)
                    ]
                },
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            validate_company_access("OTHER-COMPANY")

    def test_validate_company_access_no_permissions_at_all_allows_any_company(self):
        """No Company user permissions at all means no restriction (empty allowed list)."""
        from sotrama.tp.settings import validate_company_access

        with (
            patch("sotrama.tp.settings.frappe.db.exists", return_value=True),
            patch(
                "frappe.permissions.get_user_permissions",
                return_value={"Company": []},
            ),
        ):
            result = validate_company_access("ANY-COMPANY")
            self.assertEqual(result, "ANY-COMPANY")

    def test_validate_company_access_applicable_for_with_empty_matches_allows_any_company(
        self,
    ):
        """applicable_for given but no matching scoped permissions means no restriction."""
        from sotrama.tp.settings import validate_company_access

        with (
            patch("sotrama.tp.settings.frappe.db.exists", return_value=True),
            patch(
                "frappe.permissions.get_user_permissions",
                return_value={"Company": []},
            ),
        ):
            result = validate_company_access("ANY-COMPANY", "Vehicle")
            self.assertEqual(result, "ANY-COMPANY")

    def test_risk_opportunity_list_scope_equals_its_document_permission(self):
        """A Risk Opportunity appears in a list exactly when the user may read it."""
        company = _get_test_company()
        template = frappe.db.get_value(
            "Company", company, ["default_currency", "country"], as_dict=True
        )
        other_company = frappe.get_doc(
            {
                "doctype": "Company",
                "company_name": f"Scope Test {uuid.uuid4().hex[:6]}",
                "abbr": f"SC{uuid.uuid4().hex[:5].upper()}",
                "default_currency": template.default_currency,
                "country": template.country,
            }
        )
        frappe.local.flags.ignore_chart_of_accounts = True
        try:
            other_company.insert(ignore_permissions=True)
        finally:
            frappe.local.flags.ignore_chart_of_accounts = False

        risks = {
            name: frappe.get_doc(
                {
                    "doctype": "Risk Opportunity",
                    "company": name,
                    "risk_description": "Company scope regression check",
                    "evaluation": "Moderate",
                    "risk_type": "Risk",
                    "probability": "3 - Possible",
                    "impact": "3 - Moderate",
                }
            ).insert(ignore_permissions=True)
            for name in (company, other_company.name)
        }

        user = f"risk-scope-{uuid.uuid4().hex[:8]}@example.invalid"
        frappe.get_doc(
            {
                "doctype": "User",
                "email": user,
                "first_name": "Risk Scope",
                "send_welcome_email": 0,
            }
        ).insert(ignore_permissions=True).add_roles("Fleet Manager")
        self.addCleanup(frappe.set_user, "Administrator")

        def scope(applicable_for, permitted_company):
            frappe.get_doc(
                {
                    "doctype": "User Permission",
                    "user": user,
                    "allow": "Company",
                    "for_value": permitted_company,
                    "applicable_for": applicable_for,
                }
            ).insert(ignore_permissions=True)
            frappe.set_user(user)
            try:
                visible = {
                    row.name
                    for row in frappe.get_list(
                        "Risk Opportunity", fields=["name"], limit=0
                    )
                }
                readable = {}
                for name, risk in risks.items():
                    try:
                        readable[name] = bool(
                            frappe.has_permission(
                                "Risk Opportunity", "read", doc=risk.name
                            )
                        )
                    except frappe.PermissionError:
                        readable[name] = False
            finally:
                frappe.set_user("Administrator")
            return {name: risk.name in visible for name, risk in risks.items()}, readable

        # A Company permission scoped to another DocType leaves Risk Opportunities open.
        listed, readable = scope("Fleet Vehicle", company)
        self.assertEqual(listed, {company: True, other_company.name: True})
        self.assertEqual(listed, readable)

        # A Company permission scoped to Risk Opportunity limits both views.
        listed, readable = scope("Risk Opportunity", company)
        self.assertEqual(listed, {company: True, other_company.name: False})
        self.assertEqual(listed, readable)

    def test_company_link_is_required_on_all_company_scoped_fleet_records(self):
        for doctype in (
            "Fleet Vehicle",
            "Fleet Driver",
            "Operational Task",
            "Maintenance Job Card",
            "Vehicle Inspection",
            "Breakdown Incident",
            "Fleet Maintenance Plan",
            "Fleet Logistics Plan",
            "Vehicle Meter Reading",
            "Company Classification",
            "Risk Opportunity",
        ):
            with self.subTest(doctype=doctype):
                self.assertTrue(
                    frappe.get_meta(doctype, cached=False).get_field("company").reqd,
                    f"{doctype}.company must be mandatory for company isolation",
                )


class TestFleetChildTableAndAttachmentSecurity(IntegrationTestCase):
    def test_meter_reading_document_permission_requires_vehicle_read_access(self):
        from sotrama.permissions import vehicle_meter_reading_has_permission

        doc = frappe._dict(vehicle="VEH-001", company="COMPANY-001")
        with (
            patch(
                "sotrama.permissions.enforce_fleet_company_user_permissions",
                return_value=True,
            ),
            patch("frappe.has_permission", return_value=False) as has_permission,
        ):
            self.assertFalse(
                vehicle_meter_reading_has_permission(
                    doc, user="fleet@example.invalid", ptype="read"
                )
            )
        has_permission.assert_called_once_with(
            "Fleet Vehicle",
            "read",
            doc="VEH-001",
            user="fleet@example.invalid",
            ignore_share_permissions=True,
        )

    def test_meter_reading_lists_follow_vehicle_visibility(self):
        from sotrama import hooks as app_hooks
        from sotrama.permissions import vehicle_meter_reading_query_conditions

        self.assertEqual(
            app_hooks.permission_query_conditions["Vehicle Meter Reading"],
            "sotrama.permissions.vehicle_meter_reading_query_conditions",
        )
        with (
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("frappe.has_permission", return_value=True),
            patch(
                "frappe.get_list",
                return_value=[
                    frappe._dict(name="VEH-001"),
                    frappe._dict(name="VEH-002"),
                ],
            ),
            patch("frappe.db.escape", side_effect=lambda value: f"'{value}'"),
        ):
            self.assertEqual(
                vehicle_meter_reading_query_conditions("fleet@example.invalid"),
                "`tabVehicle Meter Reading`.`vehicle` IN ('VEH-001', 'VEH-002')",
            )

        with (
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("frappe.has_permission", return_value=True),
            patch("frappe.get_list", return_value=[]),
        ):
            self.assertEqual(
                vehicle_meter_reading_query_conditions("fleet@example.invalid"),
                "1=0",
            )

        with patch("frappe.get_roles", return_value=["System Manager"]):
            self.assertIsNone(
                vehicle_meter_reading_query_conditions("system@example.invalid")
            )

    def test_child_tables_are_only_queryable_through_parent_forms(self):
        from sotrama import hooks as app_hooks
        from sotrama.permissions import (
            COMPANY_SCOPED_FLEET_CHILD_TABLES,
            SOTRAMA_CHILD_TABLE_DOCTYPES,
            _check_sotrama_child_table_rpc_access,
            sotrama_child_table_query_conditions,
        )

        expected_hooks = {
            **dict.fromkeys(
                COMPANY_SCOPED_FLEET_CHILD_TABLES,
                "sotrama.permissions.sotrama_child_table_query_conditions",
            ),
            "Driver Compliance Record": "sotrama.permissions.driver_compliance_record_query_conditions",
            "TP Company Defaults": "sotrama.permissions.tp_company_defaults_query_conditions",
        }
        self.assertEqual(set(SOTRAMA_CHILD_TABLE_DOCTYPES), set(expected_hooks))
        for doctype, hook in expected_hooks.items():
            with self.subTest(doctype=doctype):
                self.assertTrue(frappe.get_meta(doctype, cached=False).istable)
                self.assertEqual(app_hooks.permission_query_conditions[doctype], hook)

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
        ):
            for doctype in SOTRAMA_CHILD_TABLE_DOCTYPES:
                with self.subTest(doctype=doctype):
                    self.assertEqual(
                        sotrama_child_table_query_conditions(
                            "fleet@example.invalid", doctype=doctype
                        ),
                        "1=0",
                    )
                    with self.assertRaises(frappe.PermissionError):
                        _check_sotrama_child_table_rpc_access(doctype)

        with (
            patch.dict(frappe.session, {"user": "system@example.invalid"}),
            patch("frappe.get_roles", return_value=["System Manager"]),
        ):
            for doctype in SOTRAMA_CHILD_TABLE_DOCTYPES:
                self.assertIsNone(
                    sotrama_child_table_query_conditions(
                        "system@example.invalid", doctype=doctype
                    )
                )
                _check_sotrama_child_table_rpc_access(doctype)

    def test_generic_child_table_rpc_wrappers_reject_company_scoped_rows(self):
        from sotrama.permissions import (
            get_list_with_tp_settings_permissions,
            get_value_with_tp_settings_field_permissions,
            validate_link_and_fetch_without_tp_settings_singleton,
        )

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
        ):
            with self.assertRaises(frappe.PermissionError):
                get_list_with_tp_settings_permissions(
                    "Vehicle Document", parent="Fleet Vehicle"
                )
            with self.assertRaises(frappe.PermissionError):
                get_value_with_tp_settings_field_permissions(
                    "Vehicle Document", "attachment", parent="Fleet Vehicle"
                )
            with self.assertRaises(frappe.PermissionError):
                validate_link_and_fetch_without_tp_settings_singleton(
                    "Vehicle Document", "VEH-DOC-001"
                )

    def test_fleet_and_driver_file_shares_are_rejected(self):
        from sotrama.permissions import (
            COMPANY_SCOPED_FLEET_CHILD_TABLES,
            COMPANY_SCOPED_FLEET_DOCTYPES,
            PRIVATE_DRIVER_ATTACHMENT_DOCTYPES,
            prevent_unsafe_fleet_docsharing,
        )

        attached_doctypes = (
            COMPANY_SCOPED_FLEET_DOCTYPES
            | set(COMPANY_SCOPED_FLEET_CHILD_TABLES)
            | PRIVATE_DRIVER_ATTACHMENT_DOCTYPES
        )
        for doctype in attached_doctypes:
            file_doc = frappe._dict(
                name="FILE-FLEET-001",
                attached_to_doctype=doctype,
                attached_to_name="PARENT-001",
            )
            with (
                self.subTest(attached_doctype=doctype),
                patch("frappe.get_doc", return_value=file_doc),
                self.assertRaises(frappe.PermissionError),
            ):
                prevent_unsafe_fleet_docsharing(
                    frappe._dict(
                        share_doctype="File",
                        share_name="FILE-FLEET-001",
                        user="recipient@example.invalid",
                        everyone=0,
                        read=1,
                    )
                )

        with patch(
            "frappe.get_doc",
            return_value=frappe._dict(
                name="FILE-COMMUNICATION", attached_to_doctype="Communication"
            ),
        ):
            prevent_unsafe_fleet_docsharing(
                frappe._dict(
                    share_doctype="File",
                    share_name="FILE-COMMUNICATION",
                    user="recipient@example.invalid",
                    everyone=0,
                    read=1,
                )
            )

    def test_legacy_fleet_file_shares_are_removed_during_migration_cleanup(self):
        from sotrama.permissions import remove_unsafe_fleet_docshares

        fleet_share = frappe._dict(name="SHARE-FLEET-FILE", share_name="FILE-FLEET")
        non_fleet_share = frappe._dict(name="SHARE-NON-FLEET", share_name="FILE-NON-FLEET")
        fleet_file_doc = frappe._dict(
            name="FILE-FLEET", attached_to_doctype="Vehicle Document", attached_to_name="VD-001"
        )
        non_fleet_file_doc = frappe._dict(
            name="FILE-NON-FLEET", attached_to_doctype="Communication", attached_to_name="COMM-001"
        )

        # Mutable share list to model database state transitions.
        shares = [fleet_share]

        def get_all_side_effect(doctype, filters=None, **kwargs):
            return list(shares)

        # First run: Fleet file share exists and is removed.
        with (
            patch("frappe.get_all", side_effect=get_all_side_effect),
            patch("frappe.get_doc", return_value=fleet_file_doc),
            patch("frappe.db.delete") as delete,
        ):
            remove_unsafe_fleet_docshares(doctype="File", name="FILE-FLEET")
            delete.assert_called_once_with("DocShare", {"name": "SHARE-FLEET-FILE"})

        # Simulate the deletion persisting in the database.
        shares.clear()

        # Second run: share is gone, no deletion attempted (idempotent).
        with (
            patch("frappe.get_all", side_effect=get_all_side_effect),
            patch("frappe.get_doc", return_value=fleet_file_doc),
            patch("frappe.db.delete") as delete_again,
        ):
            remove_unsafe_fleet_docshares(doctype="File", name="FILE-FLEET")
            delete_again.assert_not_called()

        # Non-fleet file shares are preserved across both runs.
        shares.append(non_fleet_share)
        with (
            patch("frappe.get_all", side_effect=get_all_side_effect),
            patch("frappe.get_doc", return_value=non_fleet_file_doc),
            patch("frappe.db.delete") as delete_non_fleet,
        ):
            remove_unsafe_fleet_docshares(doctype="File", name="FILE-NON-FLEET")
            delete_non_fleet.assert_not_called()

    def test_file_updates_remove_shares_when_attached_to_or_detached_from_fleet(self):
        from sotrama import hooks as app_hooks
        from sotrama.permissions import remove_unsafe_fleet_docshares_for_file

        # A File becoming attached to a Fleet document triggers share cleanup.
        # No previous attachment (new file); current doc has fleet metadata.
        attached_file = frappe._dict(
            name="FILE-ATTACHED",
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-001",
            get_doc_before_save=lambda: None,
        )
        with patch("frappe.db.delete") as delete:
            remove_unsafe_fleet_docshares_for_file(attached_file)
            delete.assert_called_once_with(
                "DocShare",
                {"share_doctype": "File", "share_name": "FILE-ATTACHED"},
            )

        # A File detaching from a Fleet document: previous doc carries the
        # old attachment metadata; current doc is detached.
        detached_file = frappe._dict(
            name="FILE-DETACHED",
            attached_to_doctype=None,
            attached_to_name=None,
            get_doc_before_save=lambda: frappe._dict(
                attached_to_doctype="Vehicle Document",
                attached_to_name="VD-001",
            ),
        )
        with patch("frappe.db.delete") as delete:
            remove_unsafe_fleet_docshares_for_file(detached_file)
            delete.assert_called_once_with(
                "DocShare",
                {"share_doctype": "File", "share_name": "FILE-DETACHED"},
            )

        # A File moving between Fleet documents: previous fleet metadata
        # triggers cleanup even though current doc is also fleet-scoped.
        moved_file = frappe._dict(
            name="FILE-MOVED",
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-002",
            get_doc_before_save=lambda: frappe._dict(
                attached_to_doctype="Fleet Vehicle",
                attached_to_name="VEH-001",
            ),
        )
        with patch("frappe.db.delete") as delete:
            remove_unsafe_fleet_docshares_for_file(moved_file)
            delete.assert_called_once_with(
                "DocShare",
                {"share_doctype": "File", "share_name": "FILE-MOVED"},
            )

        # An unrelated file (not fleet-scoped) must not have its shares deleted.
        unrelated_file = frappe._dict(
            name="FILE-UNRELATED",
            attached_to_doctype="Communication",
            attached_to_name="COMM-001",
            get_doc_before_save=lambda: None,
        )
        with patch("frappe.db.delete") as delete:
            remove_unsafe_fleet_docshares_for_file(unrelated_file)
            delete.assert_not_called()

        self.assertEqual(
            app_hooks.doc_events["File"]["before_validate"],
            "sotrama.permissions.secure_company_scoped_fleet_attachment",
        )
        self.assertEqual(
            app_hooks.doc_events["File"]["before_insert"],
            "sotrama.permissions.secure_driver_private_attachment",
        )
        self.assertEqual(
            app_hooks.doc_events["File"]["before_save"],
            "sotrama.permissions.secure_driver_private_attachment",
        )
        self.assertEqual(
            app_hooks.doc_events["File"]["on_update"],
            [
                "sotrama.permissions.secure_driver_private_attachment",
                "sotrama.permissions.remove_unsafe_fleet_docshares_for_file",
            ],
        )

    def test_company_scoped_fleet_attachments_are_always_private(self):
        from sotrama.permissions import (
            COMPANY_SCOPED_FLEET_DOCTYPES,
            SOTRAMA_CHILD_TABLE_DOCTYPES,
            file_has_permission,
            secure_company_scoped_fleet_attachment,
        )

        for doctype in COMPANY_SCOPED_FLEET_DOCTYPES | SOTRAMA_CHILD_TABLE_DOCTYPES:
            file_doc = frappe._dict(
                attached_to_doctype=doctype,
                attached_to_name="PARENT-001",
                is_private=0,
            )
            with self.subTest(attached_to_doctype=doctype):
                secure_company_scoped_fleet_attachment(file_doc)
                self.assertEqual(file_doc.is_private, 1)

        unrelated_file = frappe._dict(
            attached_to_doctype="Communication",
            is_private=0,
        )
        secure_company_scoped_fleet_attachment(unrelated_file)
        self.assertEqual(unrelated_file.is_private, 0)

        detached_file = frappe._dict(
            attached_to_doctype=None,
            is_private=0,
            get_doc_before_save=lambda: frappe._dict(
                attached_to_doctype="Vehicle Document",
                attached_to_name="VEH-001",
            ),
        )
        with (
            patch("sotrama.permissions._redact_driver_attachment_comments"),
            patch("sotrama.permissions._clear_attached_file_field"),
        ):
            secure_company_scoped_fleet_attachment(detached_file)
        self.assertEqual(detached_file.is_private, 1)
        self.assertEqual(detached_file.sotrama_private_fleet_attachment, 1)
        self.assertEqual(detached_file.owner, "Administrator")
        self.assertFalse(
            file_has_permission(
                detached_file, user="fleet@example.invalid", ptype="read"
            )
        )

    def test_company_scoped_fleet_attachments_reject_remote_urls(self):
        from sotrama.permissions import secure_company_scoped_fleet_attachment

        remote_file = frappe._dict(
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-001",
            file_url="https://files.example.invalid/vehicle.pdf",
            is_private=0,
        )
        with self.assertRaises(frappe.ValidationError):
            secure_company_scoped_fleet_attachment(remote_file)

        # A file with only a doctype (no attached document name) is not yet
        # attached to a specific company-scoped record, so this hook does not
        # apply the remote-URL rejection.
        partial_file = frappe._dict(
            attached_to_doctype="Fleet Vehicle",
            file_url="https://files.example.invalid/vehicle.pdf",
            is_private=0,
        )
        secure_company_scoped_fleet_attachment(partial_file)

        # An unattached file is not company-scoped either.
        unattached_file = frappe._dict(
            file_url="https://files.example.invalid/file.pdf",
            is_private=0,
        )
        secure_company_scoped_fleet_attachment(unattached_file)

        # A local private file attached to a company-scoped Fleet record is
        # accepted (not rejected): it has no remote URL to block.
        local_private_file = frappe._dict(
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-001",
            file_url="/private/files/fleet.pdf",
            is_private=1,
        )
        secure_company_scoped_fleet_attachment(local_private_file)
        self.assertEqual(local_private_file.is_private, 1)

    def test_fleet_file_download_checks_parent_scope_before_owner_shortcut(self):
        from sotrama.overrides.file import DriverPrivateFileMixin

        class FileBase:
            def is_downloadable(self):
                # Frappe's File.has_permission grants the owner access before
                # checking the attached parent document.
                return True

        class TestFile(DriverPrivateFileMixin, FileBase):
            pass

        file_doc = TestFile()
        with (
            patch.dict(frappe.session, {"user": "former-owner@example.invalid"}),
            patch(
                "sotrama.permissions.is_driver_private_attachment", return_value=False
            ),
            patch(
                "sotrama.permissions.is_company_scoped_fleet_attachment",
                return_value=True,
            ),
            patch(
                "sotrama.permissions.can_access_company_scoped_fleet_attachment",
                return_value=False,
            ) as can_access_parent,
        ):
            self.assertFalse(file_doc.is_downloadable())

        can_access_parent.assert_called_once_with(
            file_doc, "former-owner@example.invalid", ptype="read"
        )

        with (
            patch.dict(frappe.session, {"user": "authorized@example.invalid"}),
            patch(
                "sotrama.permissions.is_driver_private_attachment", return_value=False
            ),
            patch(
                "sotrama.permissions.is_company_scoped_fleet_attachment",
                return_value=True,
            ),
            patch(
                "sotrama.permissions.can_access_company_scoped_fleet_attachment",
                return_value=True,
            ) as can_access_parent,
        ):
            self.assertTrue(file_doc.is_downloadable())

        can_access_parent.assert_called_once_with(
            file_doc, "authorized@example.invalid", ptype="read"
        )

    def test_file_controller_mixin_sets_privacy_before_storage_insert(self):
        from sotrama.overrides.file import DriverPrivateFileMixin
        from sotrama.permissions import (
            DRIVER_FILE_PRIVACY_FIELD,
            FLEET_FILE_PRIVACY_FIELD,
        )

        class FileBase:
            def before_insert(self):
                self.private_when_stored = self.is_private
                if getattr(self, "copy_existing", False):
                    self.file_url = "/files/copied.pdf"
                return "stored"

            def save_file(self, content=None, **kwargs):
                self.saved_content = content
                return "saved"

            def after_insert(self):
                self.base_after_insert_called = True
                return "after"

            def on_update(self):
                self.base_on_update_called = True
                return "updated"

        class TestFile(DriverPrivateFileMixin, FileBase):
            def __init__(self, attached_to_doctype, copy_existing=False):
                self.name = "FILE-TEST"
                self.attached_to_doctype = attached_to_doctype
                self.attached_to_name = "PARENT-001"
                self.file_url = None
                self.is_private = 0
                self.copy_existing = copy_existing

            def get(self, fieldname):
                return getattr(self, fieldname, None)

            def handle_is_private_changed(self):
                self.file_url = self.file_url.replace("/files/", "/private/files/")

        fleet_file = TestFile("Fleet Vehicle")
        self.assertEqual(fleet_file.before_insert(), "stored")
        self.assertEqual(fleet_file.private_when_stored, 1)
        self.assertEqual(getattr(fleet_file, FLEET_FILE_PRIVACY_FIELD), 1)

        copied_fleet_file = TestFile("Fleet Vehicle", copy_existing=True)
        copied_fleet_file.before_insert()
        self.assertEqual(copied_fleet_file.file_url, "/private/files/copied.pdf")

        with (
            patch(
                "sotrama.permissions.secure_duplicate_fleet_file_rows",
                return_value=True,
            ) as secure_duplicates,
            patch(
                "frappe.db.get_value",
                return_value=frappe._dict(
                    file_url="/private/files/fleet.pdf", is_private=1
                ),
            ) as get_file_values,
        ):
            self.assertEqual(fleet_file.after_insert(), "after")
        secure_duplicates.assert_called_once_with(fleet_file)
        get_file_values.assert_called_once_with(
            "File", "FILE-TEST", ["file_url", "is_private"], as_dict=True
        )
        self.assertEqual(fleet_file.file_url, "/private/files/fleet.pdf")
        with (
            patch(
                "sotrama.permissions.secure_duplicate_fleet_file_rows",
                return_value=True,
            ) as secure_duplicates,
            patch(
                "frappe.db.get_value",
                return_value=frappe._dict(
                    file_url="/private/files/fleet.pdf", is_private=1
                ),
            ),
        ):
            self.assertEqual(fleet_file.on_update(), "updated")
        secure_duplicates.assert_called_once_with(fleet_file)

        driver_file = TestFile("Driver Compliance Record")
        driver_file.before_insert()
        self.assertEqual(driver_file.private_when_stored, 1)
        self.assertEqual(getattr(driver_file, DRIVER_FILE_PRIVACY_FIELD), 1)
        self.assertEqual(getattr(driver_file, FLEET_FILE_PRIVACY_FIELD), 1)
        with patch(
            "sotrama.permissions.secure_duplicate_fleet_file_rows"
        ) as secure_duplicates:
            driver_file.after_insert()
            driver_file.on_update()
        secure_duplicates.assert_not_called()

        ordinary_file = TestFile("Communication")
        ordinary_file.before_insert()
        self.assertEqual(ordinary_file.private_when_stored, 0)

    def test_file_controller_mixin_blocks_reuse_of_fleet_file_content(self):
        from sotrama.overrides.file import DriverPrivateFileMixin

        class FileBase:
            def before_insert(self):
                self.base_insert_called = True

            def save_file(self, content=None, **kwargs):
                self.base_save_called = True

            def get_content(self):
                return b"decoded fleet content"

        class TestFile(DriverPrivateFileMixin, FileBase):
            def __init__(self):
                self.name = "FILE-TEST"
                self.attached_to_doctype = "Communication"
                self.content_hash = "existing-fleet-hash"
                self.is_private = 0

            def get(self, fieldname):
                return getattr(self, fieldname, None)

        copied_file = TestFile()
        with (
            patch("frappe.db.exists", return_value=True),
            self.assertRaises(frappe.PermissionError),
        ):
            copied_file.before_insert()
        self.assertFalse(getattr(copied_file, "base_insert_called", False))

        uploaded_file = TestFile()
        with (
            patch(
                "frappe.core.doctype.file.utils.get_content_hash",
                return_value="existing-fleet-hash",
            ) as get_content_hash,
            patch("frappe.db.exists", return_value=True),
            self.assertRaises(frappe.PermissionError),
        ):
            uploaded_file.save_file(content="base64-payload", decode=True)
        self.assertFalse(getattr(uploaded_file, "base_save_called", False))
        get_content_hash.assert_called_once_with(b"decoded fleet content")

    def test_duplicate_fleet_file_rows_do_not_create_an_unrelated_access_path(self):
        from sotrama.permissions import (
            file_has_permission,
            is_company_scoped_fleet_attachment,
            prevent_unsafe_fleet_docsharing,
        )

        duplicate_file = frappe._dict(
            name="FILE-DUPLICATE",
            attached_to_doctype="Communication",
            content_hash="fleet-hash",
            is_private=1,
            sotrama_private_fleet_attachment=1,
        )
        with (
            patch(
                "sotrama.permissions.is_driver_private_attachment", return_value=False
            ),
        ):
            self.assertTrue(is_company_scoped_fleet_attachment(duplicate_file))
            self.assertFalse(
                file_has_permission(
                    duplicate_file, user="fleet@example.invalid", ptype="read"
                )
            )
            with (
                patch("frappe.get_doc", return_value=duplicate_file),
                patch.dict(frappe.session, {"user": "system@example.invalid"}),
                self.assertRaises(frappe.PermissionError),
            ):
                prevent_unsafe_fleet_docsharing(
                    frappe._dict(
                        share_doctype="File",
                        share_name="FILE-DUPLICATE",
                        user="recipient@example.invalid",
                        everyone=0,
                        read=1,
                    )
                )

    def test_fleet_file_owner_must_still_have_parent_company_permission(self):
        from sotrama.permissions import file_has_permission

        file_doc = frappe._dict(
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-001",
            owner="fleet@example.invalid",
            is_private=1,
            sotrama_private_fleet_attachment=1,
        )
        with (
            patch(
                "sotrama.permissions.is_driver_private_attachment", return_value=False
            ),
            patch("frappe.has_permission", return_value=False) as has_permission,
        ):
            self.assertFalse(
                file_has_permission(
                    file_doc, user="fleet@example.invalid", ptype="read"
                )
            )
        has_permission.assert_called_once_with(
            "Fleet Vehicle",
            "read",
            doc="VEH-001",
            user="fleet@example.invalid",
            ignore_share_permissions=True,
        )

        with (
            patch(
                "sotrama.permissions.is_driver_private_attachment", return_value=False
            ),
            patch("frappe.has_permission", return_value=True),
        ):
            self.assertTrue(
                file_has_permission(
                    file_doc, user="fleet@example.invalid", ptype="read"
                )
            )
            self.assertFalse(
                file_has_permission(
                    file_doc, user="fleet@example.invalid", ptype="share"
                )
            )

    def test_child_fleet_file_ignores_parent_docshare_without_bypassing_permlevel(self):
        from sotrama.permissions import file_has_permission

        file_doc = frappe._dict(
            attached_to_doctype="Vehicle Document",
            attached_to_name="VD-001",
            sotrama_private_fleet_attachment=1,
        )
        parent = frappe._dict(parenttype="Fleet Vehicle", parent="VEH-001")
        with (
            patch(
                "sotrama.permissions.is_driver_private_attachment", return_value=False
            ),
            patch("frappe.db.get_value", return_value=parent),
            patch("frappe.has_permission", side_effect=[True, False]) as has_permission,
        ):
            self.assertFalse(
                file_has_permission(
                    file_doc, user="fleet@example.invalid", ptype="read"
                )
            )
        self.assertEqual(has_permission.call_count, 2)
        has_permission.assert_any_call(
            "Vehicle Document",
            "read",
            doc="VD-001",
            user="fleet@example.invalid",
        )
        has_permission.assert_any_call(
            "Fleet Vehicle",
            "read",
            doc="VEH-001",
            user="fleet@example.invalid",
            ignore_share_permissions=True,
        )

    def test_driver_and_general_fleet_attachment_content_cannot_cross_privacy_scopes(
        self,
    ):
        from sotrama.permissions import prevent_fleet_attachment_content_reuse

        meta = Mock()
        meta.has_field.return_value = True
        vehicle_file = frappe._dict(
            name="VEH-FILE-001",
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-001",
            content_hash="driver-hash",
            is_new=lambda: False,
        )
        with (
            patch("frappe.get_meta", return_value=meta),
            patch("frappe.get_all", return_value=[]),
            patch(
                "frappe.db.exists",
                side_effect=lambda doctype, filters: (
                    filters.get("sotrama_private_driver_attachment") == 1
                ),
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_fleet_attachment_content_reuse(vehicle_file)

        driver_file = frappe._dict(
            name="DRV-FILE-001",
            attached_to_doctype="Fleet Driver",
            attached_to_name="DRV-001",
            content_hash="fleet-hash",
            is_new=lambda: False,
        )
        with (
            patch("frappe.get_meta", return_value=meta),
            patch("frappe.get_all", return_value=[]),
            patch(
                "frappe.db.exists",
                side_effect=lambda doctype, filters: (
                    filters.get("attached_to_doctype", [None, []])[1]
                    and "Fleet Vehicle" in filters["attached_to_doctype"][1]
                ),
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_fleet_attachment_content_reuse(driver_file)

    def test_private_file_content_cannot_be_reused_across_companies_through_child_rows(
        self,
    ):
        from sotrama.permissions import prevent_fleet_attachment_content_reuse

        file_meta = Mock()
        file_meta.has_field.side_effect = lambda field: (
            field
            in {
                "sotrama_private_fleet_attachment",
                "sotrama_private_driver_attachment",
            }
        )
        child_meta = Mock()
        child_meta.has_field.return_value = False
        vehicle_meta = Mock()
        vehicle_meta.has_field.side_effect = lambda field: field == "company"
        target = frappe._dict(
            name="FILE-TARGET",
            attached_to_doctype="Vehicle Document",
            attached_to_name="VD-A",
            content_hash="shared-fleet-content",
            is_new=lambda: False,
        )
        duplicate = frappe._dict(
            name="FILE-OTHER-COMPANY",
            attached_to_doctype="Vehicle Document",
            attached_to_name="VD-B",
            sotrama_private_fleet_attachment=1,
            sotrama_private_driver_attachment=0,
        )

        def get_meta(doctype):
            return {
                "File": file_meta,
                "Vehicle Document": child_meta,
                "Fleet Vehicle": vehicle_meta,
            }[doctype]

        def get_value(doctype, name, fields, as_dict=False):
            if doctype == "Vehicle Document":
                return frappe._dict(
                    parenttype="Fleet Vehicle",
                    parent="VEH-A" if name == "VD-A" else "VEH-B",
                )
            if doctype == "Fleet Vehicle":
                return "COMP-A" if name == "VEH-A" else "COMP-B"
            raise AssertionError(f"Unexpected lookup: {doctype} {name}")

        with (
            patch("frappe.get_meta", side_effect=get_meta),
            patch("frappe.get_all", return_value=[duplicate]),
            patch("frappe.db.get_value", side_effect=get_value),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_fleet_attachment_content_reuse(target)

        detached_duplicate = frappe._dict(
            name="FILE-DETACHED",
            attached_to_doctype=None,
            attached_to_name=None,
            sotrama_private_fleet_attachment=1,
            sotrama_private_driver_attachment=0,
        )
        with (
            patch("frappe.get_meta", side_effect=get_meta),
            patch("frappe.get_all", return_value=[detached_duplicate]),
            patch(
                "frappe.db.get_value",
                side_effect=lambda doctype, name, fields, as_dict=False: (
                    frappe._dict(parenttype="Fleet Vehicle", parent="VEH-A")
                    if doctype == "Vehicle Document"
                    else "COMP-A"
                ),
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_fleet_attachment_content_reuse(target)

        with (
            patch("frappe.get_meta", side_effect=get_meta),
            patch("frappe.get_all", return_value=[duplicate]),
            patch(
                "frappe.db.get_value",
                side_effect=lambda doctype, name, fields, as_dict=False: (
                    frappe._dict(parenttype="Fleet Vehicle", parent="VEH-A")
                    if doctype == "Vehicle Document"
                    else "COMP-A"
                ),
            ),
            patch("frappe.db.exists", return_value=False),
        ):
            prevent_fleet_attachment_content_reuse(target)

        target.file_url = "/files/protected.pdf"
        private_source = frappe._dict(
            name="FILE-PRIVATE-SOURCE",
            attached_to_doctype="Vehicle Document",
            attached_to_name="VD-B",
            file_url="/files/protected.pdf",
            is_private=1,
            sotrama_private_fleet_attachment=1,
            sotrama_private_driver_attachment=0,
        )
        with (
            patch.dict(frappe.session, {"user": "former-owner@example.invalid"}),
            patch("frappe.get_meta", side_effect=get_meta),
            patch("frappe.get_all", return_value=[private_source]),
            patch(
                "frappe.db.get_value",
                side_effect=lambda doctype, name, fields, as_dict=False: (
                    frappe._dict(parenttype="Fleet Vehicle", parent="VEH-A")
                    if doctype == "Vehicle Document"
                    else "COMP-A"
                ),
            ),
            patch(
                "sotrama.permissions.can_access_company_scoped_fleet_attachment",
                return_value=False,
            ) as can_access_source,
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_fleet_attachment_content_reuse(target)

        can_access_source.assert_called_once_with(
            private_source, "former-owner@example.invalid", ptype="read"
        )

        target.file_url = "/private/files/orphan.pdf"
        target.is_new = lambda: True
        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("frappe.get_meta", side_effect=get_meta),
            patch("frappe.get_all", return_value=[]),
            patch(
                "frappe.db.get_value",
                side_effect=lambda doctype, name, fields, as_dict=False: (
                    frappe._dict(parenttype="Fleet Vehicle", parent="VEH-A")
                    if doctype == "Vehicle Document"
                    else "COMP-A"
                ),
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_fleet_attachment_content_reuse(target)

        target.is_new = lambda: False
        target.get_doc_before_save = lambda: frappe._dict(
            file_url="/private/files/previous.pdf"
        )
        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch("frappe.get_meta", side_effect=get_meta),
            patch("frappe.get_all", return_value=[]),
            patch(
                "frappe.db.get_value",
                side_effect=lambda doctype, name, fields, as_dict=False: (
                    frappe._dict(parenttype="Fleet Vehicle", parent="VEH-A")
                    if doctype == "Vehicle Document"
                    else "COMP-A"
                ),
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            prevent_fleet_attachment_content_reuse(target)

    def test_fleet_attachment_moves_require_old_parent_and_same_company(self):
        from sotrama.permissions import secure_company_scoped_fleet_attachment

        previous = frappe._dict(
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-B",
        )
        file_doc = frappe._dict(
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-A",
            file_url="/private/files/fleet.pdf",
            is_private=0,
        )
        file_doc.get_doc_before_save = lambda: previous

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch(
                "sotrama.permissions.is_direct_company_scoped_fleet_attachment",
                return_value=True,
            ),
            patch(
                "sotrama.permissions.is_company_scoped_fleet_attachment",
                return_value=True,
            ),
            patch(
                "sotrama.permissions._get_file_attachment_company",
                side_effect=["COMP-B", "COMP-A"],
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            secure_company_scoped_fleet_attachment(file_doc)

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch(
                "sotrama.permissions.is_direct_company_scoped_fleet_attachment",
                return_value=True,
            ),
            patch(
                "sotrama.permissions.is_company_scoped_fleet_attachment",
                return_value=True,
            ),
            patch(
                "sotrama.permissions._get_file_attachment_company",
                side_effect=["COMP-A", "COMP-A"],
            ),
            patch(
                "sotrama.permissions.can_access_company_scoped_fleet_attachment",
                return_value=False,
            ) as can_access_previous,
            self.assertRaises(frappe.PermissionError),
        ):
            secure_company_scoped_fleet_attachment(file_doc)

        can_access_previous.assert_called_once_with(
            previous, "fleet@example.invalid", ptype="write"
        )

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch(
                "sotrama.permissions.is_direct_company_scoped_fleet_attachment",
                return_value=True,
            ),
            patch(
                "sotrama.permissions.is_company_scoped_fleet_attachment",
                return_value=True,
            ),
            patch(
                "sotrama.permissions._get_file_attachment_company",
                side_effect=["COMP-A", "COMP-A"],
            ),
            patch(
                "sotrama.permissions.can_access_company_scoped_fleet_attachment",
                return_value=True,
            ),
            patch("sotrama.permissions.prevent_fleet_attachment_content_reuse"),
        ):
            secure_company_scoped_fleet_attachment(file_doc)

        self.assertEqual(file_doc.is_private, 1)

    def test_detached_fleet_protected_file_cannot_be_reattached_by_regular_user(self):
        from sotrama.permissions import secure_company_scoped_fleet_attachment

        previous = frappe._dict(
            attached_to_doctype=None,
            attached_to_name=None,
            sotrama_private_fleet_attachment=1,
        )
        file_doc = frappe._dict(
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-NEW",
            file_url="/private/files/detached.pdf",
            is_private=1,
        )
        file_doc.get_doc_before_save = lambda: previous

        with (
            patch.dict(frappe.session, {"user": "fleet@example.invalid"}),
            patch("frappe.get_roles", return_value=["Fleet Manager"]),
            patch(
                "sotrama.permissions.is_direct_company_scoped_fleet_attachment",
                side_effect=[True, False],
            ),
            patch(
                "sotrama.permissions.is_company_scoped_fleet_attachment",
                return_value=True,
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            secure_company_scoped_fleet_attachment(file_doc)

    def test_file_query_conditions_hide_detached_fleet_provenance_rows(self):
        from sotrama.permissions import file_query_conditions

        meta = Mock()
        meta.has_field.return_value = True
        with patch("frappe.get_meta", return_value=meta):
            conditions = file_query_conditions("fleet@example.invalid")

        self.assertIn("fleet_private_file", conditions)
        self.assertIn("sotrama_private_fleet_attachment", conditions)
        self.assertIn("Fleet Vehicle", conditions)
        self.assertIn("NOT IN", conditions)
        self.assertIn(
            "COALESCE(`tabFile`.`sotrama_private_fleet_attachment`, 0) = 0",
            conditions,
        )
        self.assertIsNone(file_query_conditions("Administrator"))

    def test_fleet_attachment_docinfo_hides_unrelated_duplicate_rows(self):
        from sotrama.permissions import _filter_fleet_attachment_metadata

        docinfo = frappe._dict(
            attachments=[
                frappe._dict(name="FILE-DUPLICATE"),
                frappe._dict(name="FILE-DIRECT"),
            ],
            attachment_logs=[frappe._dict(content="Attachment added")],
        )
        response = frappe._dict(docinfo=docinfo)
        with (
            patch("frappe.response", response),
            patch(
                "sotrama.permissions._get_unrelated_fleet_attachment_names",
                return_value={"FILE-DUPLICATE"},
            ),
        ):
            _filter_fleet_attachment_metadata("Fleet Vehicle", "VEH-001")

        self.assertEqual(
            [attachment.name for attachment in docinfo.attachments],
            ["FILE-DIRECT"],
        )
        self.assertEqual(docinfo.attachment_logs, [])


class TestMaintenanceJobCardBreakdownLifecycle(IntegrationTestCase):
    """Prove breakdown links are workflow-managed and company-scoped.

    The previous coverage called ``_validate_system_managed_fields`` and
    ``_validate_breakdown_links`` directly with patched ``frappe.db.get_value``,
    ``frappe.has_permission`` and ``validate_company_access``, so a job card
    that stopped enforcing these rules on the real path stayed green. These
    tests patch nothing: a real Breakdown Incident submit creates its job card,
    and every refusal comes from a real insert or save.
    """

    def setUp(self):
        self.company = _get_test_company()

    def _submitted_vehicle(self, company=None):
        vehicle = frappe.get_doc(
            {
                "doctype": "Fleet Vehicle",
                "company": company or self.company,
                "license_plate": f"JC-{uuid.uuid4().hex[:10].upper()}",
            }
        )
        vehicle.current_odometer = 0
        vehicle.current_engine_hours = 0
        vehicle.insert(ignore_permissions=True)
        vehicle.submit()
        return vehicle

    def _draft_incident(self, vehicle):
        return frappe.get_doc(
            {
                "doctype": "Breakdown Incident",
                "company": vehicle.company,
                "vehicle": vehicle.name,
                "incident_date": now_datetime(),
                "description": "Hydraulic hose burst on the return line.",
            }
        )

    def _submitted_incident(self, vehicle):
        incident = self._draft_incident(vehicle)
        incident.insert(ignore_permissions=True)
        incident.submit()
        return incident

    def _draft_job_card(self, vehicle, **values):
        return frappe.get_doc(
            {
                "doctype": "Maintenance Job Card",
                "company": vehicle.company,
                "vehicle": vehicle.name,
                "job_nature": "Breakdown",
                "job_date": getdate(now_datetime()),
                **values,
            }
        )

    def _make_company(self):
        """Create a second real Company, as the Fleet Vehicle tests do."""
        base = frappe.db.get_value(
            "Company", self.company, ["country", "default_currency"], as_dict=True
        )
        suffix = uuid.uuid4().hex[:6].upper()
        company = frappe.get_doc(
            {
                "doctype": "Company",
                "company_name": f"Sotrama Job Card Check {suffix}",
                "abbr": f"J{suffix[:3]}",
                "default_currency": base.default_currency,
                "country": base.country,
                "create_chart_of_accounts_based_on": "Standard Template",
            }
        )
        company.insert(ignore_permissions=True)
        return company.name

    def test_breakdown_submit_creates_the_linked_job_card(self):
        vehicle = self._submitted_vehicle()
        incident = self._submitted_incident(vehicle)

        incident.reload()
        self.assertTrue(incident.linked_job_card)
        job_card = frappe.get_doc("Maintenance Job Card", incident.linked_job_card)
        self.assertEqual(job_card.linked_breakdown_incident, incident.name)
        self.assertEqual(job_card.vehicle, vehicle.name)
        self.assertEqual(job_card.company, vehicle.company)

        # The workflow-owned card still saves and keeps its link.
        job_card.save()
        self.assertEqual(job_card.docstatus, 0)
        self.assertEqual(job_card.linked_breakdown_incident, incident.name)

    def test_user_written_breakdown_links_are_refused_by_the_workflow_rule(self):
        vehicle = self._submitted_vehicle()
        incident = self._submitted_incident(vehicle)

        for fieldname in ("linked_breakdown", "linked_breakdown_incident"):
            with self.subTest(fieldname=fieldname):
                job_card = self._draft_job_card(vehicle, **{fieldname: incident.name})
                with self.assertRaises(frappe.ValidationError) as raised:
                    job_card.insert(ignore_permissions=True)
                self.assertIn(
                    "Stock Entry and schedule history fields are managed by the "
                    "maintenance workflow.",
                    str(raised.exception),
                )

    def test_breakdown_link_must_match_the_job_card_vehicle(self):
        vehicle = self._submitted_vehicle()
        incident = self._submitted_incident(vehicle)
        other_vehicle = self._submitted_vehicle()

        job_card = self._draft_job_card(
            other_vehicle, linked_breakdown_incident=incident.name
        )
        with self.assertRaises(frappe.ValidationError) as raised:
            job_card.insert(ignore_permissions=True)
        self.assertIn(
            "Linked Breakdown Incident must belong to the same Company and "
            "Vehicle as this Job Card.",
            str(raised.exception),
        )

    def test_breakdown_link_from_another_company_is_refused(self):
        other_company = self._make_company()
        other_vehicle = self._submitted_vehicle(company=other_company)
        incident = self._draft_incident(other_vehicle)
        incident.insert(ignore_permissions=True)
        vehicle = self._submitted_vehicle()

        job_card = self._draft_job_card(vehicle, linked_breakdown=incident.name)
        with self.assertRaises(frappe.ValidationError) as raised:
            job_card.insert(ignore_permissions=True)
        self.assertIn(
            "Linked Breakdown Incident must belong to the same Company and "
            "Vehicle as this Job Card.",
            str(raised.exception),
        )

    def test_breakdown_link_must_point_at_a_submitted_incident(self):
        vehicle = self._submitted_vehicle()
        incident = self._draft_incident(vehicle)
        incident.insert(ignore_permissions=True)

        job_card = self._draft_job_card(vehicle, linked_breakdown_incident=incident.name)
        with self.assertRaises(frappe.ValidationError) as raised:
            job_card.insert(ignore_permissions=True)
        self.assertIn(
            "Linked Breakdown Incident must be submitted.", str(raised.exception)
        )


class TestMaintenanceJobCardStockScheduleLifecycle(IntegrationTestCase):
    """Prove stock and schedule links stay workflow-managed on the real path.

    The previous coverage built a ``new_doc`` and called
    ``_validate_system_managed_fields`` directly, so a real insert or save that
    stopped refusing a user-written ``stock_entry`` or
    ``linked_maintenance_schedule`` stayed green. These tests patch nothing: the
    forged links point at real records, so link validation cannot be the
    refusal, and every message comes from a real document write.
    """

    def setUp(self):
        self.company = _get_test_company()
        if not frappe.db.exists("Stock Entry Type", "Material Issue"):
            frappe.get_doc(
                {
                    "doctype": "Stock Entry Type",
                    "name": "Material Issue",
                    "purpose": "Material Issue",
                    "is_standard": 1,
                }
            ).insert(ignore_permissions=True)

    def _submitted_vehicle(self):
        vehicle = frappe.get_doc(
            {
                "doctype": "Fleet Vehicle",
                "company": self.company,
                "license_plate": f"SS-{uuid.uuid4().hex[:10].upper()}",
            }
        )
        vehicle.current_odometer = 0
        vehicle.current_engine_hours = 0
        vehicle.insert(ignore_permissions=True)
        vehicle.submit()
        return vehicle

    def _draft_job_card(self, vehicle, **values):
        return frappe.get_doc(
            {
                "doctype": "Maintenance Job Card",
                "company": vehicle.company,
                "vehicle": vehicle.name,
                "job_nature": "Repair",
                "job_date": getdate(now_datetime()),
                **values,
            }
        )

    def _stock_item(self):
        """Create a stock Item, seeding the masters a bare test site lacks."""
        item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
        if not item_group:
            if not frappe.db.exists("Item Group", "All Item Groups"):
                frappe.get_doc(
                    {
                        "doctype": "Item Group",
                        "item_group_name": "All Item Groups",
                        "is_group": 1,
                    }
                ).insert(ignore_permissions=True)
            item_group = frappe.get_doc(
                {
                    "doctype": "Item Group",
                    "item_group_name": f"Sotrama Stock Link Parts {uuid.uuid4().hex[:6]}",
                    "parent_item_group": "All Item Groups",
                    "is_group": 0,
                }
            ).insert(ignore_permissions=True)
            item_group = item_group.name
        stock_uom = frappe.db.get_value("UOM", {}, "name")
        if not stock_uom:
            stock_uom = frappe.get_doc(
                {"doctype": "UOM", "uom_name": "Sotrama Stock Link Unit"}
            ).insert(ignore_permissions=True)
            stock_uom = stock_uom.name
        return frappe.get_doc(
            {
                "doctype": "Item",
                "item_code": f"SOTRAMA-SS-{uuid.uuid4().hex[:8].upper()}",
                "item_name": "Sotrama Stock Link Part",
                "item_group": item_group,
                "stock_uom": stock_uom,
                "is_stock_item": 1,
                "uoms": [{"uom": stock_uom, "conversion_factor": 1}],
            }
        ).insert(ignore_permissions=True)

    def _draft_stock_entry(self):
        """Create a real Stock Entry so only the workflow rule can refuse it."""
        if not frappe.db.exists("Stock Entry Type", "Material Issue"):
            frappe.get_doc(
                {
                    "doctype": "Stock Entry Type",
                    "name": "Material Issue",
                    "purpose": "Material Issue",
                }
            ).insert(ignore_permissions=True)
        item = self._stock_item()
        warehouse = frappe.db.get_value(
            "Warehouse", {"company": self.company, "is_group": 0}, "name"
        )
        stock_entry = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Issue",
                "company": self.company,
                "items": [
                    {
                        "item_code": item.name,
                        "qty": 1,
                        "s_warehouse": warehouse,
                        "allow_zero_valuation_rate": 1,
                    }
                ],
            }
        )
        stock_entry.insert(ignore_permissions=True)
        return stock_entry

    def _submitted_plan(self, vehicle):
        job_type = frappe.get_doc(
            {
                "doctype": "Maintenance Job Type",
                "job_category": "General",
                "job_type_name": f"Stock Link Service {uuid.uuid4().hex[:8]}",
            }
        ).insert(ignore_permissions=True)
        plan = frappe.get_doc(
            {
                "doctype": "Fleet Maintenance Plan",
                "vehicle": vehicle.name,
                "job_type": job_type.name,
                "schedule_type": "Calendar",
                "interval_months": 6,
                "last_service_date": getdate(now_datetime()),
            }
        )
        plan.insert(ignore_permissions=True)
        plan.submit()
        return plan

    def test_user_written_workflow_links_are_refused_on_insert(self):
        vehicle = self._submitted_vehicle()
        stock_entry = self._draft_stock_entry()
        plan = self._submitted_plan(vehicle)

        for fieldname, value in (
            ("stock_entry", stock_entry.name),
            ("linked_maintenance_schedule", plan.name),
        ):
            with self.subTest(fieldname=fieldname):
                job_card = self._draft_job_card(vehicle, **{fieldname: value})
                with self.assertRaises(frappe.ValidationError) as raised:
                    job_card.insert(ignore_permissions=True)
                self.assertIn(
                    "Stock Entry and schedule history fields are managed by the "
                    "maintenance workflow.",
                    str(raised.exception),
                )

    def test_a_saved_card_refuses_changed_workflow_links(self):
        vehicle = self._submitted_vehicle()
        stock_entry = self._draft_stock_entry()
        plan = self._submitted_plan(vehicle)

        job_card = self._draft_job_card(vehicle)
        job_card.insert(ignore_permissions=True)
        self.assertEqual(job_card.docstatus, 0)

        job_card.stock_entry = stock_entry.name
        with self.assertRaises(frappe.ValidationError) as raised:
            job_card.save()
        self.assertIn(
            "Stock Entry is managed by the maintenance workflow.",
            str(raised.exception),
        )

        # A refused save already bumped `modified`, so reload before retrying.
        job_card.reload()
        job_card.linked_maintenance_schedule = plan.name
        with self.assertRaises(frappe.ValidationError) as raised:
            job_card.save()
        self.assertIn(
            "Linked Fleet Maintenance Plan is managed by the maintenance workflow.",
            str(raised.exception),
        )

        job_card.reload()
        self.assertFalse(job_card.stock_entry)
        self.assertFalse(job_card.linked_maintenance_schedule)

    def test_a_card_without_workflow_links_still_saves(self):
        vehicle = self._submitted_vehicle()
        job_card = self._draft_job_card(vehicle)

        job_card.insert(ignore_permissions=True)
        job_card.save()

        self.assertEqual(job_card.docstatus, 0)
        self.assertFalse(job_card.stock_entry)
        self.assertFalse(job_card.linked_maintenance_schedule)
