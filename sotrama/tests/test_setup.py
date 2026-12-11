# Frappe integration tests for Sotrama setup behavior.

import ast
import json
import re
from pathlib import Path
from unittest.mock import Mock, call, patch

import frappe
from frappe.tests import IntegrationTestCase

from sotrama.tests.helpers import (
    _sotrama_package_path,
)


class TestSotramaSetup(IntegrationTestCase):
    """Protect against incompatible hook value shapes across installed apps."""

    def test_fleet_doctypes_do_not_replace_erpnext_core_doctypes(self):
        core_vehicle = frappe.get_meta("Vehicle", cached=False)
        core_driver = frappe.get_meta("Driver", cached=False)
        core_schedule = frappe.get_meta("Maintenance Schedule", cached=False)
        delivery_trip = frappe.get_meta("Delivery Trip", cached=False)
        maintenance_visit = frappe.get_meta("Maintenance Visit", cached=False)

        self.assertTrue(core_vehicle.has_field("license_plate"))
        self.assertTrue(core_vehicle.has_field("make"))
        self.assertTrue(core_driver.has_field("full_name"))
        self.assertTrue(core_driver.has_field("driving_license_category"))
        self.assertTrue(core_schedule.has_field("customer"))
        self.assertTrue(core_schedule.has_field("items"))
        self.assertEqual(delivery_trip.get_field("vehicle").options, "Vehicle")
        self.assertEqual(delivery_trip.get_field("driver").options, "Driver")
        self.assertEqual(
            maintenance_visit.get_field("maintenance_schedule").options,
            "Maintenance Schedule",
        )

        self.assertEqual(frappe.get_meta("Fleet Vehicle").module, "TP")
        self.assertEqual(frappe.get_meta("Fleet Driver").module, "TP")
        self.assertEqual(frappe.get_meta("Fleet Maintenance Plan").module, "TP")
        self.assertEqual(frappe.get_meta("Fleet Logistics Plan").module, "TP")

    def test_logistics_plan_is_company_scoped_and_uses_a_child_allocation_table(self):
        plan_meta = frappe.get_meta("Fleet Logistics Plan", cached=False)
        allocation_meta = frappe.get_meta("Fleet Logistics Plan Allocation", cached=False)
        self.assertTrue(plan_meta.is_submittable)
        self.assertTrue(plan_meta.get_field("company").reqd)
        self.assertEqual(
            plan_meta.get_field("allocations").options,
            "Fleet Logistics Plan Allocation",
        )
        self.assertTrue(allocation_meta.istable)
        self.assertEqual(allocation_meta.title_field, "allocation_title")
        self.assertTrue(allocation_meta.get_field("allocation_title").read_only)

        task_meta = frappe.get_meta("Operational Task", cached=False)
        self.assertEqual(task_meta.get_field("logistics_plan").options, "Fleet Logistics Plan")
        self.assertEqual(task_meta.get_field("logistics_plan_allocation").fieldtype, "Data")
        self.assertTrue(task_meta.get_field("logistics_allocation_title").read_only)
        self.assertEqual(task_meta.get_field("equipment_operator").options, "Fleet Driver")
        self.assertTrue(task_meta.get_field("service_performed").mandatory_depends_on)

    def test_risk_opportunity_has_inherent_and_residual_assessment_fields(self):
        meta = frappe.get_meta("Risk Opportunity", cached=False)
        for fieldname in (
            "risk_type",
            "process_reference",
            "probability",
            "impact",
            "inherent_risk_score",
            "risk_response",
            "residual_probability",
            "residual_impact",
            "residual_risk_score",
            "action_effectiveness",
            "review_date",
            "review_notes",
        ):
            self.assertTrue(meta.has_field(fieldname), fieldname)
        self.assertTrue(meta.get_field("inherent_risk_score").read_only)
        self.assertTrue(meta.get_field("residual_risk_score").read_only)
        self.assertTrue(meta.get_field("residual_probability").allow_on_submit)
        self.assertTrue(meta.get_field("residual_impact").allow_on_submit)

    def test_fleet_roles_can_read_quality_procedures_without_editing_them(self):
        from sotrama.setup.install import ensure_quality_procedure_read_access

        ensure_quality_procedure_read_access()
        for role in ("Fleet Manager", "Workshop"):
            permission = frappe.db.get_value(
                "Custom DocPerm",
                {
                    "parent": "Quality Procedure",
                    "role": role,
                    "permlevel": 0,
                    "if_owner": 0,
                },
                ["read", "write", "create", "delete"],
                as_dict=True,
            )
            self.assertIsNotNone(permission, role)
            self.assertEqual(permission.read, 1, role)
            self.assertFalse(permission.write, role)
            self.assertFalse(permission.create, role)
            self.assertFalse(permission.delete, role)

    def test_legacy_risk_doctype_patch_never_discards_existing_records(self):
        from sotrama.patches.v1_5.rename_risk_opportunity import execute

        def exists(doctype, name):
            return doctype == "DocType" and name in {
                "ISO Risk Opportunity",
                "Risk Opportunity",
            }

        with (
            patch.object(frappe.db, "exists", side_effect=exists),
            patch.object(frappe.db, "table_exists", return_value=True),
            patch.object(frappe.db, "count", return_value=2),
            patch.object(frappe, "delete_doc") as delete_doc,
            patch.object(frappe, "throw", side_effect=frappe.ValidationError),
            self.assertRaises(frappe.ValidationError),
        ):
            execute()

        delete_doc.assert_not_called()

    def test_risk_rename_patch_preserves_customized_replacement_print_format(self):
        from sotrama.patches.v1_5.rename_risk_opportunity import execute

        legacy_names = {"E.MNG.11 Risk Opportunity Record"}

        def exists(doctype, name):
            if doctype == "Print Format":
                return name in legacy_names | {"Risk Opportunity Record"}
            return False

        with (
            patch.object(frappe.db, "exists", side_effect=exists),
            patch.object(
                frappe.db,
                "get_value",
                side_effect=[
                    frappe._dict(standard="Yes", custom_format=0),
                    frappe._dict(standard="No", custom_format=1),
                    frappe._dict(standard="No", custom_format=1),
                ],
            ),
            patch.object(frappe, "delete_doc") as delete_doc,
            patch.object(frappe, "rename_doc") as rename_doc,
            patch.object(frappe, "get_doc") as get_doc,
            patch.object(frappe, "clear_cache"),
        ):
            execute()

        delete_doc.assert_not_called()
        rename_doc.assert_not_called()
        get_doc.assert_not_called()

    def test_logistics_print_formats_are_installed_as_builder_beta(self):
        expected_doctypes = {
            "Logistics Plan": "Fleet Logistics Plan",
            "Operational Task Record": "Operational Task",
            "Stock Transfer Voucher": "Stock Entry",
            "Asset Movement Voucher": "Asset Movement",
            "Goods Receipt Voucher": "Stock Entry",
            "Material Issue Voucher": "Stock Entry",
        }
        for name, doctype in expected_doctypes.items():
            print_format = frappe.get_doc("Print Format", name)
            with self.subTest(print_format=name):
                self.assertEqual(print_format.doc_type, doctype)
                self.assertEqual(print_format.print_format_for, "DocType")
                self.assertEqual(print_format.print_format_builder_beta, 1)
                self.assertEqual(print_format.print_format_builder, 0)
                self.assertEqual(print_format.custom_format, 0)

    def test_record_print_formats_are_builder_beta_only(self):
        for name in (
            "Maintenance Job Card",
            "Risk Opportunity Record",
        ):
            print_format = frappe.get_doc("Print Format", name)
            self.assertEqual(print_format.print_format_builder_beta, 1, name)
            self.assertEqual(print_format.print_format_builder, 0, name)
            self.assertEqual(print_format.custom_format, 0, name)

    def test_job_card_release_approval_fields_are_system_managed_and_privileged(self):
        meta = frappe.get_meta("Maintenance Job Card", cached=False)
        for fieldname in (
            "technician_signoff_by",
            "technician_signoff_at",
            "return_to_service_status",
            "return_to_service_approved_by",
            "return_to_service_approved_at",
        ):
            self.assertTrue(meta.get_field(fieldname).read_only, fieldname)
        self.assertEqual(meta.get_field("return_to_service_notes").permlevel, 1)

        self.assertTrue(
            any(p.role == "Fleet Manager" and p.permlevel == 1 and p.write for p in meta.permissions)
        )
        self.assertTrue(
            any(p.role == "System Manager" and p.permlevel == 1 and p.write for p in meta.permissions)
        )
        self.assertFalse(
            any(p.role == "Workshop" and p.permlevel == 1 and p.write for p in meta.permissions)
        )

    def test_sotrama_print_formats_use_only_the_builder_beta_format(self):
        print_format_root = _sotrama_package_path() / "tp" / "print_format"
        paths = sorted(print_format_root.glob("*/*.json"))
        self.assertTrue(paths)

        for path in paths:
            with self.subTest(print_format=path.name):
                record = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(record.get("print_format_builder_beta"), 1)
                self.assertEqual(record.get("print_format_builder"), 0)
                self.assertEqual(record.get("custom_format"), 0)
                layout = json.loads(record["format_data"])
                self.assertIsInstance(layout, dict)
                self.assertIsInstance(layout.get("sections"), list)


class TestSotramaSetupLifecycle(IntegrationTestCase):
    """Cover install hooks, setup defaults, and Frappe v16 compatibility."""

    def test_frappe_16_todo_schema_uses_description_not_title(self):
        todo_meta = frappe.get_meta("ToDo")
        self.assertTrue(todo_meta.has_field("description"))
        self.assertFalse(todo_meta.has_field("title"))

    def test_frappe_16_has_permission_calls_do_not_pass_removed_print_logs(self):
        offenders = []
        for path in _sotrama_package_path().rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if not isinstance(node.func, ast.Attribute):
                    continue
                if node.func.attr != "has_permission":
                    continue
                if any(keyword.arg == "print_logs" for keyword in node.keywords):
                    offenders.append(f"{path}:{node.lineno}")
        self.assertEqual(offenders, [])

    def test_fleet_workspace_number_cards_count_only_submitted_records(self):
        number_cards = {
            "active_vehicles": "Fleet Vehicle",
            "vehicles_out_of_service": "Fleet Vehicle",
            "active_maintenance_plans": "Fleet Maintenance Plan",
        }
        for card_name, doctype in number_cards.items():
            with self.subTest(card=card_name):
                card_path = (
                    _sotrama_package_path()
                    / "tp"
                    / "number_card"
                    / card_name
                    / f"{card_name}.json"
                )
                card = json.loads(card_path.read_text(encoding="utf-8"))
                filters = json.loads(card["filters_json"])
                self.assertIn([doctype, "docstatus", "=", 1], filters)

    def test_sotrama_home_workspace_has_central_setup_cards(self):
        workspace_path = (
            _sotrama_package_path()
            / "sotrama"
            / "workspace"
            / "sotrama"
            / "sotrama.json"
        )
        workspace = json.loads(workspace_path.read_text(encoding="utf-8"))
        card_names = {
            block.get("data", {}).get("card_name")
            for block in json.loads(workspace["content"])
            if block.get("type") == "card"
        }
        self.assertEqual(card_names, {"Company & HR Setup", "Fleet Configuration"})
        links = {
            link.get("link_to")
            for link in workspace["links"]
            if link.get("type") == "Link"
        }
        self.assertEqual(
            links,
            {"Company", "Designation", "Sotrama Settings", "TP Settings"},
        )
        self.assertTrue(
            all(
                link.get("link_type") in {"DocType", "Page", "Report"}
                for link in workspace["links"]
                if link.get("type") == "Link"
            )
        )
        workspace_roles = {row["role"] for row in workspace["roles"]}
        self.assertTrue(
            {"System Manager", "Fleet Manager", "Workshop"}.issubset(workspace_roles)
        )

    def test_app_install_does_not_trigger_an_unnecessary_yarn_install(self):
        app_path = Path(frappe.get_app_path("sotrama"))
        self.assertFalse(
            (app_path / "package.json").exists(),
            "Sotrama has no Node dependencies; package.json makes Bench run Yarn and can dirty the Git checkout.",
        )

    def test_declared_patches_resolve_to_real_python_modules(self):
        app_path = _sotrama_package_path()
        patch_file = app_path / "patches.txt"
        for line in patch_file.read_text(encoding="utf-8").splitlines():
            dotted_path = line.strip()
            if not dotted_path or dotted_path.startswith(("#", "[")):
                continue
            module_path = app_path.joinpath(*dotted_path.split(".")[1:]).with_suffix(
                ".py"
            )
            self.assertTrue(
                module_path.is_file(), f"Patch module does not exist: {dotted_path}"
            )

    def test_default_fleet_masters_are_created_for_a_fresh_install(self):
        self.assertTrue(
            frappe.db.exists("Vehicle Make", {"make_name": "Mercedes-Benz"})
        )
        self.assertTrue(frappe.db.exists("Vehicle Make", {"make_name": "Volvo"}))
        self.assertTrue(
            frappe.db.exists("Maintenance Job Type", {"job_type_name": "Oil Change"})
        )
        self.assertTrue(
            frappe.get_meta("File", cached=False).has_field(
                "sotrama_private_driver_attachment"
            )
        )
        self.assertTrue(
            frappe.get_meta("File", cached=False).has_field(
                "sotrama_private_fleet_attachment"
            )
        )
        self.assertTrue(
            frappe.db.get_single_value("Sotrama Settings", "setup_initialized")
        )
        setup_marker = frappe.get_meta("Sotrama Settings", cached=False).get_field(
            "setup_initialized"
        )
        self.assertTrue(setup_marker.hidden)
        self.assertTrue(setup_marker.read_only)

    def test_before_install_ensures_driver_and_fleet_attachment_privacy_metadata(self):
        from sotrama.setup import install

        with (
            patch.object(install, "ensure_roles"),
            patch.object(install, "repair_orphaned_module_definitions"),
            patch(
                "sotrama.permissions._ensure_driver_file_privacy_field"
            ) as ensure_field,
            patch(
                "sotrama.permissions._ensure_fleet_file_privacy_field"
            ) as ensure_fleet_field,
        ):
            install.prepare_before_install()

        ensure_field.assert_called_once_with()
        ensure_fleet_field.assert_called_once_with()

    def test_before_install_refuses_to_claim_an_unowned_fleet_file_privacy_field(self):
        from sotrama.permissions import _ensure_fleet_file_privacy_field

        foreign_field = frappe._dict(
            name="File-sotrama_private_fleet_attachment",
            fieldtype="Data",
            module="Custom",
            is_system_generated=1,
            description="Created by another app.",
        )
        with (
            patch(
                "frappe.db.get_value",
                return_value=foreign_field,
            ),
            patch("sotrama.permissions.create_custom_fields") as create_fields,
            self.assertRaises(frappe.ValidationError),
        ):
            _ensure_fleet_file_privacy_field()

        create_fields.assert_not_called()

    def test_after_migrate_retries_only_an_incomplete_first_install(self):
        from sotrama.setup import install

        with (
            patch.object(install.frappe.db, "table_exists", return_value=True),
            patch.object(install.frappe.db, "get_single_value", return_value=0),
            patch.object(install, "initialize_app") as initialize,
            patch("sotrama.setup.stock_entry.ensure_stock_entry_document_fields") as ensure_fields,
            patch("sotrama.setup.quality.ensure_quality_procedure_profile_fields") as ensure_quality_fields,
        ):
            install.recover_incomplete_install()

        initialize.assert_called_once_with()
        ensure_fields.assert_called_once_with()
        ensure_quality_fields.assert_called_once_with()

        with (
            patch.object(install.frappe.db, "table_exists", return_value=True),
            patch.object(install.frappe.db, "get_single_value", return_value=1),
            patch.object(install, "ensure_quality_procedure_read_access") as ensure_read,
            patch.object(install, "initialize_app") as initialize,
            patch("sotrama.setup.stock_entry.ensure_stock_entry_document_fields") as ensure_fields,
            patch("sotrama.setup.quality.ensure_quality_procedure_profile_fields") as ensure_quality_fields,
        ):
            install.recover_incomplete_install()

        initialize.assert_not_called()
        ensure_read.assert_called_once_with()
        ensure_fields.assert_called_once_with()
        ensure_quality_fields.assert_called_once_with()

        with (
            patch.object(install.frappe.db, "table_exists", return_value=False),
            patch.object(install, "initialize_app") as initialize,
        ):
            install.recover_incomplete_install()

        initialize.assert_not_called()

    def test_before_install_refuses_to_claim_an_unowned_file_privacy_field(self):
        from sotrama.permissions import _ensure_driver_file_privacy_field

        foreign_field = frappe._dict(
            name="File-sotrama_private_driver_attachment",
            fieldtype="Data",
            module="Custom",
            is_system_generated=1,
            description="Created by another app.",
        )
        with (
            patch(
                "frappe.db.get_value",
                return_value=foreign_field,
            ),
            patch("sotrama.permissions.create_custom_fields") as create_fields,
            self.assertRaises(frappe.ValidationError),
        ):
            _ensure_driver_file_privacy_field()

        create_fields.assert_not_called()

    def test_regional_setup_entrypoint_remains_available(self):
        from sotrama.setup import setup

        self.assertTrue(callable(setup))
        self.assertIsNone(setup(company="SOTRAMA"))

    def test_sotrama_settings_doctype_is_inside_its_declared_module(self):
        module_path = Path(frappe.get_module_path("Sotrama"))
        self.assertTrue(
            (
                module_path / "doctype" / "sotrama_settings" / "sotrama_settings.json"
            ).is_file()
        )

    def test_standard_workspace_exports_have_importable_names(self):
        app_path = _sotrama_package_path()
        workspace_files = {
            app_path / "sotrama" / "workspace" / "sotrama" / "sotrama.json": "Sotrama",
            app_path
            / "tp"
            / "workspace"
            / "sotrama_fleet"
            / "sotrama_fleet.json": "Sotrama Fleet",
            app_path
            / "tp"
            / "workspace"
            / "fleet_management_reports"
            / "fleet_management_reports.json": "Fleet Management Reports",
        }

        for path, expected_name in workspace_files.items():
            workspace = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(workspace.get("doctype"), "Workspace")
            self.assertTrue(workspace.get("name"), f"Missing import name in {path}")
            self.assertEqual(workspace["name"], expected_name)


class TestSotramaTranslations(IntegrationTestCase):
    """Keep French catalogues valid and aligned with the live Frappe renderer."""

    def test_french_translation_catalog_is_valid_and_covers_fleet_workflows(self):
        catalog_path = _sotrama_package_path() / "locale" / "fr.po"
        catalog = catalog_path.read_text(encoding="utf-8")

        for source, expected in (
            ("Fleet Vehicle", "Véhicule"),
            ("Technical Specifications", "Caractéristiques techniques"),
            ("Driver / Operator", "Conducteur / opérateur"),
            ("Fleet Cost Analysis", "Analyse des coûts du parc"),
            ("Handling", "Manutention"),
            ("Lifting", "Levage"),
            ("No", "Non"),
            ("Yes", "Oui"),
            (
                "Registration Certificate",
                "Certificat d'immatriculation (carte grise)",
            ),
            (
                "Enable Algerian registration fields",
                "Activer les identifiants d'immatriculation algériens",
            ),
            ("Add Custom Check", "Ajouter un contrôle personnalisé"),
            (
                "Import Missing BTPH Job Titles",
                "Importer les intitulés BTPH manquants",
            ),
            (
                "Job Type Name is required",
                "Le nom du type d'intervention est obligatoire",
            ),
            (
                "Enter the manufacturer's name. This value is also used as the readable record ID.",
                "Saisissez le nom du constructeur. Cette valeur sert également d'identifiant lisible de la fiche.",
            ),
            (
                "Enter the manufacturer's model designation. The internal record ID is generated from the selected make and model name.",
                "Saisissez la désignation du modèle du constructeur. L'identifiant interne de la fiche est généré à partir de la marque sélectionnée et du nom du modèle.",
            ),
            (
                "Officially Confirmed Not Subject",
                "Non soumis (confirmation officielle)",
            ),
        ):
            self.assertIn(f'msgid "{source}"\nmsgstr "{expected}"', catalog)

    def test_frappe_loads_compiled_french_translations_when_available(self):
        def translate_to_french(message):
            return frappe._(message, lang="fr")

        translation_paths = (
            Path(
                frappe.get_site_path(
                    "assets", "locale", "fr", "LC_MESSAGES", "sotrama.mo"
                )
            ),
            Path(
                frappe.get_site_path(
                    "..", "assets", "locale", "fr", "LC_MESSAGES", "sotrama.mo"
                )
            ).resolve(),
        )
        if not any(path.is_file() for path in translation_paths):
            self.skipTest("French translations have not been compiled on this site.")

        self.assertEqual(translate_to_french("Fleet Vehicle"), "Véhicule")
        self.assertEqual(
            translate_to_french("Registration Certificate"),
            "Certificat d'immatriculation (carte grise)",
        )
        self.assertEqual(
            translate_to_french("VEHICLE INSPECTION"), "CONTRÔLE DU VÉHICULE"
        )

    def test_french_catalog_covers_custom_doctype_labels_options_and_ui_messages(self):
        package_path = _sotrama_package_path()
        from babel.messages.pofile import read_po

        catalog_path = package_path / "locale" / "fr.po"
        with catalog_path.open("rb") as source_file:
            catalog = read_po(source_file)
        translations = {}
        msgids = set()
        for message in catalog:
            if not message.id:
                continue
            msgids.add(message.id)
            values = (
                tuple(message.string.values())
                if isinstance(message.string, dict)
                else message.string
                if isinstance(message.string, (tuple, list))
                else (message.string,)
            )
            if values and all(values):
                translations.setdefault(message.id, []).append(message.string)

        def assert_translated(message, description):
            self.assertIn(message, msgids, description)
            self.assertIn(
                message,
                translations,
                f"Empty French translation: {description}",
            )

        non_translatable_options = {
            "A1",
            "A",
            "B",
            "B(E)",
            "C1",
            "C1(E)",
            "C",
            "C(E)",
            "D",
            "D(E)",
            "F",
            "m²",
            "m³",
            "t",
            "km",
        }

        for path in package_path.rglob("*.json"):
            try:
                definition = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(definition, dict):
                continue
            if definition.get("doctype") == "DocType" and definition.get("description"):
                assert_translated(
                    definition["description"],
                    f"French DocType description: {path}",
                )
            for field in definition.get("fields", []):
                label = field.get("label")
                if label:
                    assert_translated(label, f"French label: {path}:{label}")
                if field.get("description"):
                    assert_translated(
                        field["description"],
                        f"French field description: {path}:{field.get('fieldname')}",
                    )
                if field.get("fieldtype") == "Select" and field.get("options"):
                    for option in field["options"].splitlines():
                        if option and option not in non_translatable_options:
                            assert_translated(option, f"French option: {path}:{option}")
            if any(
                part in {"workspace", "report", "dashboard", "notification"}
                for part in path.parts
            ):

                def check_workspace_and_report_labels(value, location, path=path):
                    if isinstance(value, dict):
                        for key, child in value.items():
                            if (
                                key in {"label", "title", "description"}
                                and isinstance(child, str)
                                and child
                            ):
                                assert_translated(
                                    child,
                                    f"French workspace/report text: {path}:{location}/{key}",
                                )
                            check_workspace_and_report_labels(
                                child, f"{location}/{key}"
                            )
                    elif isinstance(value, list):
                        for index, child in enumerate(value):
                            check_workspace_and_report_labels(
                                child, f"{location}/{index}"
                            )

                check_workspace_and_report_labels(definition, "root")
        from sotrama.gettext.extractors.print_format import (
            is_translatable_static_text_line,
        )

        # frappe/templates/print_format/macros/: none of these renders
        # _(df.label) and none extends Data.html, so their label is
        # builder-only text.
        print_label_less = {
            "Barcode",
            "Divider",
            "FieldTemplate",
            "HTML",
            "Spacer",
            "StaticText",
            "Typst",
        }

        for path in package_path.rglob("print_format/**/*.json"):
            try:
                definition = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(definition, dict):
                continue
            format_data = definition.get("format_data")
            if not format_data:
                continue
            layout = json.loads(format_data)

            def check_print_format_content(value, location, path=path):
                if isinstance(value, dict):
                    # StaticText.html renders df.text, and HTML.html renders its
                    # prepared Jinja body: neither renderer passes df.label to _().
                    print_fieldtype = (value.get("fieldtype") or "").replace(" ", "")
                    if value.get("label") and print_fieldtype not in print_label_less:
                        assert_translated(
                            value["label"],
                            f"French print-format label: {path}:{location}",
                        )
                    if value.get("text"):
                        if value.get("fieldtype") in ("Static Text", "StaticText"):
                            # Frappe renders Static Text line by line, passing each
                            # line to _() (print_format/macros/StaticText.html), so
                            # a multi-line block is never one gettext message.
                            for line in value["text"].split("\n"):
                                if is_translatable_static_text_line(line):
                                    # frappe._ strips the msgid before lookup.
                                    assert_translated(
                                        line.strip(),
                                        f"French print-format text: {path}:{location}",
                                    )
                        else:
                            assert_translated(
                                value["text"],
                                f"French print-format text: {path}:{location}",
                            )
                    if value.get("fieldtype") == "Select" and value.get("options"):
                        for option in value["options"].splitlines():
                            if option and option not in non_translatable_options:
                                assert_translated(
                                    option,
                                    f"French print-format option: {path}:{location}",
                                )
                    if print_fieldtype == "Table":
                        # Table.html prints _(column.label or column.fieldname).
                        for column in value.get("table_columns") or []:
                            if isinstance(column, dict) and not (column.get("label") or "").strip():
                                fieldname = (column.get("fieldname") or "").strip()
                                if re.search(r"[a-zA-Z]", fieldname):
                                    assert_translated(
                                        fieldname,
                                        f"French print-format column: {path}:{location}",
                                    )
                    for key, child in value.items():
                        # A Table's builder-time fields list and merged-field
                        # labels never reach _() (Table.html:52-116).
                        if print_fieldtype == "Table" and key in {"fields", "merged_fields"}:
                            continue
                        check_print_format_content(child, f"{location}/{key}")
                elif isinstance(value, list):
                    for index, child in enumerate(value):
                        check_print_format_content(child, f"{location}/{index}")

            check_print_format_content(layout, "format_data")

        for path in package_path.rglob("*.js"):
            source = path.read_text(encoding="utf-8-sig")
            for quote, literal in re.findall(
                r"__\(\s*(['\"])(.*?)\1", source, re.DOTALL
            ):
                message = ast.literal_eval(f"{quote}{literal}{quote}")
                assert_translated(
                    message, f"French JavaScript message: {path}:{message}"
                )

        for path in package_path.rglob("*.py"):
            source = path.read_text(encoding="utf-8-sig")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                function = node.func
                is_gettext_call = (
                    isinstance(function, ast.Name) and function.id == "_"
                ) or (isinstance(function, ast.Attribute) and function.attr == "_")
                if not is_gettext_call or not node.args:
                    continue
                argument = node.args[0]
                if not isinstance(argument, ast.Constant) or not isinstance(
                    argument.value, str
                ):
                    continue
                message = argument.value
                if message == "and ":
                    continue
                assert_translated(message, f"French Python message: {path}:{message}")


class TestSotramaFleetFormConfiguration(IntegrationTestCase):
    """Protect the usability and default layout of core Fleet forms."""

    def test_primary_fleet_forms_keep_core_sections_open_and_details_collapsed(self):
        sections = {
            "Fleet Vehicle": {
                "open": ("section_vehicle_identity",),
                "collapsed": (
                    "section_specs",
                    "section_acquisition",
                    "section_assignment",
                    "section_documents",
                ),
                "single_tab": False,
                # Vehicle Identity, Acquisition & Value, Assignment & Documents,
                # plus the trailing Connections tab that hosts the dashboard.
                "tab_count": 4,
            },
            "Breakdown Incident": {
                "open": ("section_incident",),
                "collapsed": ("section_resolution", "section_evidence"),
                "single_tab": False,
                "tab_count": 2,
            },
            "Maintenance Job Card": {
                "open": ("section_work_order",),
                "collapsed": (
                    "section_diagnosis",
                    "section_execution",
                    "section_cost_summary",
                    "section_parts",
                    "section_attachments",
                ),
                "single_tab": False,
                "tab_count": 3,
            },
            "Fleet Maintenance Plan": {
                "open": ("section_plan",),
                "collapsed": ("section_last_service", "section_notes"),
                "single_tab": False,
                "tab_count": 2,
            },
            "Operational Task": {
                "open": ("section_assignment",),
                "collapsed": ("section_time", "section_output"),
                "single_tab": False,
                "tab_count": 3,
            },
            "Vehicle Inspection": {
                "open": ("section_inspection", "section_inspection_results"),
                "collapsed": (),
                "single_tab": False,
                "tab_count": 2,
            },
            "Fleet Driver": {
                "open": (
                    "section_driver_identity",
                    "section_licence",
                    "section_contact",
                ),
                "collapsed": ("section_restricted_compliance",),
                "single_tab": False,
                # Identity, Licences, Contact, plus the trailing Connections tab.
                "tab_count": 4,
            },
            "Vehicle Document": {
                "open": ("section_vehicle_document",),
                "collapsed": (),
                "single_tab": False,
            },
            "Vehicle Make": {
                "open": ("section_make",),
                "collapsed": (),
                "single_tab": False,
            },
            "Vehicle Model": {
                "open": ("section_model",),
                "collapsed": (),
                "single_tab": False,
            },
            "Company Classification": {
                "open": ("section_certificate",),
                "collapsed": (
                    "section_workforce",
                    "section_resources",
                    "section_execution",
                ),
                "single_tab": False,
            },
            "Breakdown Photo": {
                "open": ("section_breakdown_photo",),
                "collapsed": (),
                "single_tab": False,
            },
            "Inspection Item": {
                "open": ("section_checklist_item",),
                "collapsed": (),
                "single_tab": False,
            },
            "Job Card Labour": {
                "open": ("section_labour_details",),
                "collapsed": (),
                "single_tab": False,
            },
            "Job Card Other Cost": {
                "open": ("section_other_cost",),
                "collapsed": (),
                "single_tab": False,
            },
            "Job Card Part": {
                "open": ("section_part_details",),
                "collapsed": ("section_part_traceability",),
                "single_tab": False,
            },
            "Job Card Photo": {
                "open": ("section_job_photo",),
                "collapsed": (),
                "single_tab": False,
            },
            "Maintenance Job Type": {
                "open": ("section_job_type",),
                "collapsed": (),
                "single_tab": False,
            },
            "TP Settings": {
                "open": ("section_company_defaults",),
                "collapsed": (
                    "section_company_matrix",
                    "section_employee_policy",
                    "section_alert_windows",
                ),
                "single_tab": False,
            },
        }
        for doctype, expected in sections.items():
            meta = frappe.get_meta(doctype, cached=False)
            tabs = [
                field.fieldname
                for field in meta.fields
                if field.fieldtype == "Tab Break"
            ]
            if expected["single_tab"]:
                self.assertEqual(len(tabs), 1, doctype)
            if expected.get("tab_count"):
                self.assertEqual(len(tabs), expected["tab_count"], doctype)
            for fieldname in expected["open"]:
                self.assertFalse(
                    meta.get_field(fieldname).collapsible, f"{doctype}.{fieldname}"
                )
            for fieldname in expected["collapsed"]:
                self.assertTrue(
                    meta.get_field(fieldname).collapsible, f"{doctype}.{fieldname}"
                )

    def test_role_profiles_use_frappe_importable_doctype_sync(self):
        importable_doctypes = frappe.get_hooks(
            "importable_doctypes", app_name="sotrama"
        )
        self.assertIn("Role Profile", importable_doctypes)
        role_profile_meta = frappe.get_meta("Role Profile", cached=False)
        self.assertTrue(role_profile_meta.has_field("role_profile"))
        self.assertFalse(role_profile_meta.has_field("role_profile_name"))
        for profile in ("Fleet Manager", "Workshop", "Driver"):
            self.assertTrue(frappe.db.exists("Role Profile", profile))

    def test_app_metadata_is_complete_for_desk_boot(self):
        from frappe.utils.change_log import get_versions

        app_hooks = frappe.get_hooks(app_name="sotrama")
        self.assertTrue(app_hooks.get("app_name"))
        self.assertTrue(app_hooks.get("app_title"))
        self.assertTrue(app_hooks.get("app_description"))
        self.assertTrue(app_hooks.get("app_version"))

        # Reproduce the metadata lookup used by Desk boot and install-app.
        versions = get_versions()
        self.assertIn("sotrama", versions)
        self.assertEqual(versions["sotrama"]["title"], "Sotrama")
        self.assertTrue(versions["sotrama"]["description"])
        self.assertEqual(versions["sotrama"]["version"], app_hooks["app_version"][0])

    def test_global_hook_merge(self):
        hooks = frappe.get_hooks()
        self.assertIsInstance(hooks.get("app_include_js"), list)
        self.assertFalse(
            any(
                "/assets/sotrama/js/sotrama.js" in path
                for path in hooks["app_include_js"]
            )
        )
        self.assertIsInstance(hooks.get("filters_config"), list)

    def test_global_search_hook_uses_frappe_entry_shape_and_real_doctypes(self):
        hook = frappe.get_hooks("global_search_doctypes", app_name="sotrama")
        self.assertIsInstance(hook, dict)
        self.assertEqual(set(hook), {"Default"})
        self.assertTrue(hook["Default"])
        for entry in hook["Default"]:
            with self.subTest(doctype=entry):
                self.assertIsInstance(entry, dict)
                meta = frappe.get_meta(entry["doctype"], cached=False)
                self.assertFalse(meta.istable)
                self.assertTrue(
                    meta.show_name_in_global_search or meta.get_global_search_fields(),
                    f"{entry['doctype']} would be filtered out of global search",
                )


    def test_print_template_defaults_are_company_scoped_and_idempotent(self):
        from sotrama.sotrama.document_control import (
            ensure_print_templates_for_company,
            sotrama_document_metadata,
            sotrama_report_document_metadata,
        )

        companies = frappe.get_all("Company", pluck="name")
        self.assertTrue(companies)
        company = companies[0]

        ensure_print_templates_for_company(company)
        self.assertEqual(ensure_print_templates_for_company(company), 0)

        settings = frappe.get_doc("Sotrama Settings", "Sotrama Settings")
        company_rows = [row for row in settings.get("print_templates", []) if row.company == company]
        defaults = json.loads(
            Path(frappe.get_app_path("sotrama"))
            .joinpath("sotrama", "print_template_defaults.json")
            .read_text()
        )
        expected_keys = {row["document_key"] for row in defaults}
        actual_keys = {row.document_key for row in company_rows}
        self.assertTrue(expected_keys.issubset(actual_keys))
        references = [row.document_reference.casefold() for row in company_rows if row.document_reference]
        self.assertEqual(len(references), len(set(references)))

        report_metadata = sotrama_report_document_metadata(
            "Equipment Register", company, "equipment_register"
        )
        self.assertEqual(report_metadata.document_reference, "E.MNT.01")
        self.assertEqual(report_metadata.revision, "00")
        self.assertIsNone(
            sotrama_report_document_metadata("Different Report", company, "equipment_register")
        )

        stock_entry = frappe.get_doc(
            {"doctype": "Stock Entry", "company": company, "purpose": "Material Receipt"}
        )
        stock_entry.name = "SOTRAMA-PRINT-METADATA-TEST"
        receipt_metadata = sotrama_document_metadata(stock_entry, "goods_receipt_voucher")
        self.assertEqual(receipt_metadata.document_reference, "E.LOG.04")
        stock_entry.purpose = "Material Issue"
        self.assertIsNone(sotrama_document_metadata(stock_entry, "goods_receipt_voucher"))
        self.assertIsNone(sotrama_document_metadata(stock_entry, "unknown_template"))

    def test_app_lifecycle_hooks_are_import_paths(self):
        app_hooks = frappe.get_hooks(app_name="sotrama")
        self.assertEqual(
            app_hooks["before_install"][0],
            "sotrama.setup.install.prepare_before_install",
        )
        self.assertEqual(
            app_hooks["after_install"][0], "sotrama.setup.install.initialize_app"
        )
        self.assertEqual(
            app_hooks["after_migrate"][0],
            "sotrama.setup.install.recover_incomplete_install",
        )
        self.assertEqual(
            app_hooks["never_skip_patches"],
            [
                "sotrama.patches.v1_6.rename_standard_document_names",
                "sotrama.patches.v1_6.seed_print_template_metadata",
                "sotrama.patches.v1_4.initial_data_cleanup",
                "sotrama.patches.v1_5.rename_risk_opportunity",
                "sotrama.patches.v1_5.initial_meter_readings",
                "sotrama.patches.v1_5.normalize_asset_movement_print_format",
                "sotrama.patches.v1_5.normalize_maintenance_print_formats",
            ],
        )
        patches = (
            Path(frappe.get_app_path("sotrama")).joinpath("patches.txt").read_text()
        )
        self.assertIn("[pre_model_sync]", patches)
        self.assertIn("sotrama.patches.v1_6.rename_standard_document_names", patches)
        self.assertIn("[post_model_sync]", patches)
        self.assertIn("sotrama.patches.v1_4.initial_data_cleanup", patches)
        self.assertEqual(
            app_hooks["before_uninstall"][0],
            "sotrama.setup.uninstall.preserve_company_fields_on_uninstall",
        )


class TestSotramaPatchMigrations(IntegrationTestCase):
    """Exercise idempotent, conflict-safe setup and upgrade patches."""

    def test_asset_movement_print_format_patch_removes_duplicate_code_name(self):
        from sotrama.patches.v1_5.normalize_asset_movement_print_format import execute

        print_format = frappe._dict(doc_type="Asset Movement", save=Mock())
        with (
            patch.object(frappe.db, "exists", side_effect=[True, True, True]),
            patch.object(
                frappe.db,
                "get_value",
                return_value=frappe._dict(standard="Yes", custom_format=0),
            ),
            patch.object(frappe, "delete_doc") as delete_doc,
            patch.object(frappe, "get_doc", return_value=print_format),
            patch.object(frappe, "clear_cache"),
        ):
            execute()

        delete_doc.assert_called_once_with(
            "Print Format",
            "E.LOG.03 Asset Movement Voucher",
            force=True,
            ignore_permissions=True,
        )
        print_format.save.assert_not_called()

    def test_asset_movement_patch_preserves_legacy_format_when_replacement_is_customized(self):
        from sotrama.patches.v1_5.normalize_asset_movement_print_format import execute

        with (
            patch.object(frappe.db, "exists", side_effect=[True, True]),
            patch.object(
                frappe.db,
                "get_value",
                side_effect=[
                    frappe._dict(standard="Yes", custom_format=0),
                    frappe._dict(standard="No", custom_format=1),
                ],
            ),
            patch.object(frappe, "delete_doc") as delete_doc,
            patch.object(frappe, "rename_doc") as rename_doc,
            patch.object(frappe, "get_doc") as get_doc,
            patch.object(frappe, "clear_cache") as clear_cache,
        ):
            execute()

        delete_doc.assert_not_called()
        rename_doc.assert_not_called()
        get_doc.assert_not_called()
        clear_cache.assert_not_called()

    def test_maintenance_print_format_cleanup_removes_only_superseded_standard_formats(self):
        from sotrama.patches.v1_5.normalize_maintenance_print_formats import execute

        def get_value(doctype, name, fields, as_dict=False):
            if doctype == "Report":
                ref_doctype = {
                    "Equipment Register": "Fleet Vehicle",
                    "Preventive Maintenance Summary": "Fleet Maintenance Plan",
                    "Equipment History": "Fleet Vehicle",
                }[name]
                return frappe._dict(
                    report_type="Script Report", is_standard="Yes", ref_doctype=ref_doctype
                )
            if "print_format_builder_beta" in fields:
                return frappe._dict(
                    standard="Yes",
                    custom_format=0,
                    print_format_builder_beta=1,
                    doc_type="Maintenance Job Card",
                )
            return frappe._dict(standard="Yes", custom_format=0)

        with (
            patch.object(frappe.db, "exists", return_value=True),
            patch.object(frappe.db, "get_value", side_effect=get_value),
            patch.object(frappe, "delete_doc") as delete_doc,
            patch.object(frappe, "clear_cache") as clear_cache,
        ):
            execute()

        deleted_names = {call.args[1] for call in delete_doc.call_args_list}
        self.assertEqual(
            deleted_names,
            {
                "E.MNT.01 Equipment Register",
                "E.MNT.02 Preventive Maintenance Summary",
                "E.MNT.04 Equipment History",
                "E.MNT.03 - Fiche d'intervention de maintenance",
                "Maintenance Job Card Report",
            },
        )
        clear_cache.assert_called_once_with()

    def test_initial_cleanup_patch_runs_security_migrations_before_optional_company_nif(
        self,
    ):
        from sotrama.patches.v1_4.initial_data_cleanup import execute

        calls = []
        with (
            patch(
                "sotrama.setup.masters.ensure_default_masters",
                side_effect=lambda: calls.append("masters"),
            ),
            patch(
                "sotrama.migrations.fleet_documents.migrate_fleet_document_options",
                side_effect=lambda: calls.append("documents"),
            ),
            patch(
                "sotrama.migrations.fleet_reference_masters.simplify_fleet_reference_masters",
                side_effect=lambda: calls.append("reference_masters"),
            ),
            patch(
                "sotrama.migrations.navigation.remove_legacy_algerian_localization_workspace",
                side_effect=lambda: calls.append("navigation"),
            ),
            patch(
                "sotrama.migrations.fleet_master_names.normalize_fleet_master_names",
                side_effect=lambda: calls.append("master_names"),
            ),
            patch(
                "sotrama.permissions.remove_unsafe_fleet_docshares",
                side_effect=lambda: calls.append("unsafe_shares"),
            ),
            patch(
                "sotrama.migrations.security.migrate_driver_private_attachments",
                side_effect=lambda: calls.append("driver_files"),
            ),
            patch(
                "sotrama.permissions.migrate_fleet_attachments_private",
                side_effect=lambda: calls.append("fleet_files"),
            ),
            patch(
                "sotrama.migrations.security.remediate_fleet_alert_todo_assignments",
                side_effect=lambda: calls.append("fleet_todos"),
            ),
            patch(
                "sotrama.tp.doctype.vehicle_document.vehicle_document.refresh_vehicle_document_statuses",
                side_effect=lambda: calls.append("document_status"),
            ),
            patch(
                "sotrama.migrations.company.migrate_legacy_company_nif",
                side_effect=lambda: (
                    calls.append("company_nif")
                    or {"copied": 1, "conflicts": 0, "skipped": 0}
                ),
            ) as migrate_nif,
            patch(
                "sotrama.migrations.company.hide_managed_legacy_company_nif",
                side_effect=lambda result: calls.append("company_nif_hidden"),
            ) as hide_legacy_nif,
        ):
            execute()

        migrate_nif.assert_called_once_with()
        hide_legacy_nif.assert_called_once_with(
            {"copied": 1, "conflicts": 0, "skipped": 0}
        )
        self.assertEqual(
            calls,
            [
                "unsafe_shares",
                "driver_files",
                "fleet_files",
                "fleet_todos",
                "masters",
                "documents",
                "reference_masters",
                "navigation",
                "master_names",
                "document_status",
                "company_nif",
                "company_nif_hidden",
            ],
        )

    def test_fleet_attachment_migration_makes_existing_files_private(self):
        from sotrama.permissions import (
            COMPANY_SCOPED_FLEET_DOCTYPES,
            SOTRAMA_CHILD_TABLE_DOCTYPES,
            migrate_fleet_attachments_private,
        )

        attached_doctypes = sorted(
            COMPANY_SCOPED_FLEET_DOCTYPES | SOTRAMA_CHILD_TABLE_DOCTYPES
        )
        fleet_rows = [
            frappe._dict(name="FILE-001", content_hash=None),
            frappe._dict(name="FILE-002", content_hash=None),
        ]
        with (
            patch(
                "frappe.get_all",
                return_value=fleet_rows,
            ) as get_files,
            patch("sotrama.permissions._ensure_fleet_file_privacy_field"),
            patch("frappe.get_doc") as get_doc,
        ):
            file_docs = []
            for file_url in ("/files/one.pdf", "/files/two.pdf"):
                file_doc = Mock(is_private=0, file_url=file_url)
                file_doc.get.side_effect = lambda field: (
                    False if field == "is_remote_file" else None
                )
                file_docs.append(file_doc)
            get_doc.side_effect = file_docs
            migrate_fleet_attachments_private()

        get_files.assert_called_once_with(
            "File",
            filters={"attached_to_doctype": ["in", attached_doctypes]},
            fields=["name", "content_hash"],
            limit=0,
        )
        self.assertEqual(
            get_doc.call_args_list,
            [call("File", "FILE-001"), call("File", "FILE-002")],
        )
        for file_doc in file_docs:
            self.assertEqual(file_doc.is_private, 1)
            file_doc.save.assert_called_once_with(ignore_permissions=True)

    def test_fleet_attachment_migration_validates_already_private_content_groups(self):
        from sotrama.permissions import migrate_fleet_attachments_private

        fleet_row = frappe._dict(name="FILE-PRIVATE", content_hash="existing-hash")
        file_doc = Mock(is_private=1, file_url="/private/files/existing.pdf")
        file_doc.get.side_effect = lambda field: {
            "is_remote_file": False,
            "content_hash": "existing-hash",
            "sotrama_private_fleet_attachment": 1,
        }.get(field)
        with (
            patch(
                "frappe.get_all",
                return_value=[fleet_row],
            ),
            patch("sotrama.permissions._ensure_fleet_file_privacy_field"),
            patch("frappe.get_doc", return_value=file_doc),
            patch(
                "sotrama.permissions.prevent_fleet_attachment_content_reuse",
                side_effect=frappe.PermissionError,
            ) as validate_reuse,
            self.assertRaises(frappe.PermissionError),
        ):
            migrate_fleet_attachments_private()

        validate_reuse.assert_called_once_with(file_doc)
        file_doc.save.assert_not_called()

    def test_fleet_attachment_migration_repairs_public_url_with_private_flag(self):
        from sotrama.permissions import migrate_fleet_attachments_private

        fleet_row = frappe._dict(name="FILE-LEGACY", content_hash=None)
        file_doc = Mock(is_private=1, file_url="/files/legacy.pdf")
        file_doc.get.side_effect = lambda field: (
            False if field == "is_remote_file" else None
        )
        with (
            patch(
                "frappe.get_all",
                return_value=[fleet_row],
            ),
            patch("sotrama.permissions._ensure_fleet_file_privacy_field"),
            patch("frappe.get_doc", return_value=file_doc),
        ):
            migrate_fleet_attachments_private()

        self.assertEqual(file_doc.is_private, 1)
        file_doc.handle_is_private_changed.assert_called_once_with()
        file_doc.save.assert_called_once_with(ignore_permissions=True)

    def test_fleet_attachment_migration_detaches_remote_urls(self):
        from sotrama.permissions import migrate_fleet_attachments_private

        file_doc = Mock(
            name="FILE-REMOTE",
            is_private=0,
            file_url="https://files.example.invalid/fleet.pdf",
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-001",
            attached_to_field="registration_document",
        )
        fleet_row = frappe._dict(name="FILE-REMOTE", content_hash=None)
        file_doc.get.side_effect = lambda field: field == "is_remote_file"
        with (
            patch(
                "frappe.get_all",
                return_value=[fleet_row],
            ),
            patch("sotrama.permissions._ensure_fleet_file_privacy_field"),
            patch("frappe.get_doc", return_value=file_doc),
            patch(
                "sotrama.permissions._redact_driver_attachment_comments"
            ) as redact,
            patch(
                "sotrama.permissions._clear_attached_file_field"
            ) as clear_field,
            patch("frappe.log_error") as log_error,
        ):
            migrate_fleet_attachments_private()

        redact.assert_called_once_with("Fleet Vehicle", "VEH-001", file_doc)
        clear_field.assert_called_once_with(file_doc)
        self.assertIsNone(file_doc.attached_to_doctype)
        self.assertIsNone(file_doc.attached_to_name)
        self.assertIsNone(file_doc.attached_to_field)
        self.assertEqual(file_doc.owner, "Administrator")
        self.assertEqual(file_doc.is_private, 1)
        file_doc.save.assert_called_once_with(ignore_permissions=True)
        log_error.assert_called_once()

    def test_fleet_attachment_migration_detaches_unrelated_duplicate_file_rows(self):
        from sotrama.permissions import migrate_fleet_attachments_private

        fleet_row = frappe._dict(name="FILE-FLEET", content_hash="fleet-hash")
        duplicate_row = frappe._dict(
            name="FILE-DUPLICATE", attached_to_doctype="Communication"
        )
        fleet_file = Mock(
            name="FILE-FLEET", is_private=1, file_url="/private/files/fleet.pdf"
        )
        fleet_file.get.side_effect = lambda field, default=None: {
            "is_remote_file": False,
            "content_hash": "fleet-hash",
            "file_url": "/private/files/fleet.pdf",
        }.get(field, getattr(fleet_file, field, default))
        duplicate_file = Mock(
            name="FILE-DUPLICATE",
            is_private=1,
            file_url="/private/files/fleet.pdf",
            attached_to_doctype="Communication",
            attached_to_name="COMM-001",
            attached_to_field="attachment",
            owner="user@example.invalid",
        )
        # Mock's name= argument sets the repr name, not the attribute. The
        # migration code reads duplicate.name, so set it explicitly.
        duplicate_file.name = "FILE-DUPLICATE"
        duplicate_file.get.side_effect = lambda field, default=None: {
            "is_remote_file": False,
        }.get(field, getattr(duplicate_file, field, default))
        get_all_calls = []

        def get_all_side_effect(doctype, filters=None, fields=None, limit=None, **kwargs):
            get_all_calls.append(filters or {})
            if filters and isinstance(filters.get("attached_to_doctype"), list):
                return [fleet_row]
            if filters and filters.get("content_hash") == "fleet-hash":
                return [duplicate_row]
            return []

        with (
            patch(
                "frappe.get_all",
                side_effect=get_all_side_effect,
            ),
            patch(
                "frappe.get_meta",
                return_value=Mock(has_field=Mock(return_value=False)),
            ),
            # frappe.db.exists is exercised by the content-reuse check with
            # real SQL; mock it so the migration's security paths run against
            # the test doubles instead of the live database.
            patch(
                "frappe.db.exists",
                return_value=False,
            ),
            patch("sotrama.permissions._ensure_fleet_file_privacy_field"),
            patch(
                "frappe.get_doc",
                side_effect=[fleet_file, duplicate_file, fleet_file, duplicate_file],
            ) as get_doc,
            # secure_duplicate_fleet_file_rows lives in sotrama.permissions and
            # resolves these helpers from that module, so patch them there.
            patch(
                "sotrama.permissions._redact_driver_attachment_comments"
            ) as redact,
            patch("sotrama.permissions._clear_attached_file_field") as clear_field,
            patch(
                "sotrama.permissions._remove_private_driver_file_shares"
            ) as remove_shares,
            patch("frappe.log_error") as log_error,
        ):
            migrate_fleet_attachments_private()
            migrate_fleet_attachments_private()

        # Capture state after the first migration run, then run again to
        # prove idempotency: a second execution must not change any state
        # or make additional side-effect calls.
        duplicate_state_after_run_1 = {
            "attached_to_doctype": duplicate_file.attached_to_doctype,
            "attached_to_name": duplicate_file.attached_to_name,
            "attached_to_field": duplicate_file.attached_to_field,
            "owner": duplicate_file.owner,
            "is_private": duplicate_file.is_private,
            "sotrama_private_fleet_attachment": duplicate_file.sotrama_private_fleet_attachment,
        }
        fleet_state_after_run_1 = {
            "is_private": fleet_file.is_private,
            "sotrama_private_fleet_attachment": fleet_file.sotrama_private_fleet_attachment,
        }
        redact_calls_after_run_1 = redact.call_count
        clear_field_calls_after_run_1 = clear_field.call_count
        remove_shares_calls_after_run_1 = remove_shares.call_count
        log_error_calls_after_run_1 = log_error.call_count
        duplicate_save_calls_after_run_1 = duplicate_file.save.call_count
        fleet_save_calls_after_run_1 = fleet_file.save.call_count

        # Second execution against the already-secured state.
        migrate_fleet_attachments_private()

        # Idempotency: state and side-effect call counts must be unchanged.
        self.assertEqual(
            duplicate_file.attached_to_doctype,
            duplicate_state_after_run_1["attached_to_doctype"],
        )
        self.assertEqual(
            duplicate_file.attached_to_name,
            duplicate_state_after_run_1["attached_to_name"],
        )
        self.assertEqual(
            duplicate_file.attached_to_field,
            duplicate_state_after_run_1["attached_to_field"],
        )
        self.assertEqual(duplicate_file.owner, duplicate_state_after_run_1["owner"])
        self.assertEqual(duplicate_file.is_private, duplicate_state_after_run_1["is_private"])
        self.assertEqual(
            duplicate_file.sotrama_private_fleet_attachment,
            duplicate_state_after_run_1["sotrama_private_fleet_attachment"],
        )
        self.assertEqual(fleet_file.is_private, fleet_state_after_run_1["is_private"])
        self.assertEqual(
            fleet_file.sotrama_private_fleet_attachment,
            fleet_state_after_run_1["sotrama_private_fleet_attachment"],
        )
        self.assertEqual(redact.call_count, redact_calls_after_run_1)
        self.assertEqual(clear_field.call_count, clear_field_calls_after_run_1)
        self.assertEqual(remove_shares.call_count, remove_shares_calls_after_run_1)
        self.assertEqual(log_error.call_count, log_error_calls_after_run_1)
        self.assertEqual(
            duplicate_file.save.call_count, duplicate_save_calls_after_run_1
        )
        self.assertEqual(fleet_file.save.call_count, fleet_save_calls_after_run_1)
        self.assertIsNone(frappe.flags.get("in_fleet_attachment_migration"))

        # Both migration runs enter the content-reuse check and the
        # duplicate sweep, so each run issues one hash query (4 total).
        attached_queries = [
            c
            for c in get_all_calls
            if isinstance(c.get("attached_to_doctype"), list)
        ]
        hash_queries = [
            c for c in get_all_calls if c.get("content_hash") == "fleet-hash"
        ]
        self.assertEqual(len(attached_queries), 2)  # once per migration run
        self.assertEqual(len(hash_queries), 4)  # 2 per migration run
        self.assertEqual(
            get_doc.call_args_list,
            [
                call("File", "FILE-FLEET"),
                call("File", "FILE-DUPLICATE"),
                call("File", "FILE-FLEET"),
                call("File", "FILE-DUPLICATE"),
            ],
        )
        redact.assert_called_once_with("Communication", "COMM-001", duplicate_file)
        clear_field.assert_called_once_with(duplicate_file)
        self.assertIsNone(duplicate_file.attached_to_doctype)
        self.assertIsNone(duplicate_file.attached_to_name)
        self.assertIsNone(duplicate_file.attached_to_field)
        self.assertEqual(duplicate_file.owner, "Administrator")
        self.assertEqual(duplicate_file.sotrama_private_fleet_attachment, 1)
        duplicate_file.save.assert_called_once_with(ignore_permissions=True)
        remove_shares.assert_called_once_with("FILE-DUPLICATE")
        log_error.assert_called_once()

    def test_initial_cleanup_patch_fails_closed_before_optional_company_nif(self):
        from sotrama.patches.v1_4.initial_data_cleanup import execute

        with (
            patch("sotrama.setup.masters.ensure_default_masters"),
            patch("sotrama.migrations.fleet_documents.migrate_fleet_document_options"),
            patch(
                "sotrama.migrations.fleet_reference_masters.simplify_fleet_reference_masters"
            ),
            patch(
                "sotrama.migrations.navigation.remove_legacy_algerian_localization_workspace"
            ),
            patch("sotrama.migrations.fleet_master_names.normalize_fleet_master_names"),
            patch("sotrama.permissions.remove_unsafe_fleet_docshares"),
            patch("sotrama.migrations.security.migrate_driver_private_attachments"),
            patch("sotrama.permissions.migrate_fleet_attachments_private"),
            patch(
                "sotrama.migrations.security.remediate_fleet_alert_todo_assignments",
                side_effect=frappe.ValidationError,
            ),
            patch(
                "sotrama.migrations.company.migrate_legacy_company_nif"
            ) as migrate_nif,
            self.assertRaises(frappe.ValidationError),
        ):
            execute()

        migrate_nif.assert_not_called()

    def test_initial_cleanup_patch_retries_when_vehicle_document_backfill_fails(self):
        from sotrama.patches.v1_4.initial_data_cleanup import execute

        with (
            patch("sotrama.setup.masters.ensure_default_masters"),
            patch("sotrama.migrations.fleet_documents.migrate_fleet_document_options"),
            patch(
                "sotrama.migrations.fleet_reference_masters.simplify_fleet_reference_masters"
            ),
            patch(
                "sotrama.migrations.navigation.remove_legacy_algerian_localization_workspace"
            ),
            patch("sotrama.migrations.fleet_master_names.normalize_fleet_master_names"),
            patch("sotrama.permissions.remove_unsafe_fleet_docshares"),
            patch("sotrama.migrations.security.migrate_driver_private_attachments"),
            patch("sotrama.permissions.migrate_fleet_attachments_private"),
            patch("sotrama.migrations.security.remediate_fleet_alert_todo_assignments"),
            patch(
                "sotrama.tp.doctype.vehicle_document.vehicle_document.refresh_vehicle_document_statuses",
                side_effect=RuntimeError("vehicle document backfill failed"),
            ),
            patch(
                "sotrama.migrations.company.migrate_legacy_company_nif"
            ) as migrate_nif,
            self.assertRaisesRegex(RuntimeError, "vehicle document backfill failed"),
        ):
            execute()

        migrate_nif.assert_not_called()

    def test_initial_cleanup_patch_does_not_mark_company_migration_failure_complete(
        self,
    ):
        from sotrama.patches.v1_4.initial_data_cleanup import execute

        with (
            patch("sotrama.setup.masters.ensure_default_masters"),
            patch("sotrama.migrations.fleet_documents.migrate_fleet_document_options"),
            patch(
                "sotrama.migrations.fleet_reference_masters.simplify_fleet_reference_masters"
            ),
            patch(
                "sotrama.migrations.navigation.remove_legacy_algerian_localization_workspace"
            ),
            patch("sotrama.migrations.fleet_master_names.normalize_fleet_master_names"),
            patch("sotrama.permissions.remove_unsafe_fleet_docshares"),
            patch("sotrama.migrations.security.migrate_driver_private_attachments"),
            patch("sotrama.permissions.migrate_fleet_attachments_private"),
            patch("sotrama.migrations.security.remediate_fleet_alert_todo_assignments"),
            patch(
                "sotrama.tp.doctype.vehicle_document.vehicle_document.refresh_vehicle_document_statuses"
            ),
            patch(
                "sotrama.migrations.company.migrate_legacy_company_nif",
                side_effect=RuntimeError("unexpected Company migration failure"),
            ),
            patch(
                "sotrama.migrations.company.hide_managed_legacy_company_nif"
            ) as hide_legacy_nif,
            self.assertRaisesRegex(
                RuntimeError, "unexpected Company migration failure"
            ),
        ):
            execute()

        hide_legacy_nif.assert_not_called()

    def test_legacy_company_nif_migration_preserves_conflicts_and_existing_tax_id(self):
        from sotrama.migrations.company import migrate_legacy_company_nif

        rows = [
            frappe._dict(name="SOTRAMA", custom_nif=" 123456789 ", tax_id=None),
            frappe._dict(name="OTHER", custom_nif="987654321", tax_id="111111111"),
            frappe._dict(name="MATCH", custom_nif="222222222", tax_id="222222222"),
        ]
        with (
            patch(
                "sotrama.migrations.company.frappe.db.table_exists", return_value=True
            ),
            patch(
                "sotrama.migrations.company.frappe.db.get_value",
                side_effect=[
                    frappe._dict(
                        name="Company-custom_nif",
                        module="Sotrama",
                        is_system_generated=1,
                        description="",
                        fieldtype="Data",
                    ),
                    frappe._dict(tax_id="123456789", custom_nif=" 123456789 "),
                ],
            ),
            patch("sotrama.migrations.company.frappe.db.has_column", return_value=True),
            patch(
                "sotrama.migrations.company.frappe.db.sql", side_effect=[rows, None]
            ) as sql,
            patch("sotrama.migrations.company.frappe.db.set_value") as set_value,
            patch("sotrama.migrations.company.frappe.clear_cache") as clear_cache,
            patch("sotrama.migrations.company.frappe.log_error") as log_error,
        ):
            result = migrate_legacy_company_nif()

        self.assertEqual(result, {"copied": 1, "conflicts": 1, "skipped": 0})
        set_value.assert_not_called()
        self.assertEqual(sql.call_count, 2)
        self.assertIn("TRIM(COALESCE(`tax_id`, '')) = ''", sql.call_args.args[0])
        self.assertEqual(sql.call_args.args[1], ("123456789", "SOTRAMA", " 123456789 "))
        clear_cache.assert_called_once_with(doctype="Company")
        log_error.assert_called_once()
        self.assertIn("OTHER", log_error.call_args.kwargs["message"])
        self.assertIn("987654321", log_error.call_args.kwargs["message"])

    def test_legacy_company_nif_migration_does_not_claim_unowned_custom_field(self):
        from sotrama.migrations.company import migrate_legacy_company_nif

        with (
            patch(
                "sotrama.migrations.company.frappe.db.table_exists", return_value=True
            ),
            patch(
                "sotrama.migrations.company.frappe.db.get_value",
                return_value=frappe._dict(
                    name="Company-custom_nif",
                    module="Custom",
                    is_system_generated=0,
                    description="User-created NIF field",
                    fieldtype="Data",
                ),
            ),
            patch("sotrama.migrations.company.frappe.db.has_column", return_value=True),
            patch("sotrama.migrations.company.frappe.db.sql") as sql,
            patch("sotrama.migrations.company.frappe.db.set_value") as set_value,
            patch("sotrama.migrations.company.frappe.log_error") as log_error,
        ):
            result = migrate_legacy_company_nif()

        self.assertEqual(result, {"copied": 0, "conflicts": 0, "skipped": 1})
        sql.assert_not_called()
        set_value.assert_not_called()
        log_error.assert_called_once()

    def test_legacy_company_nif_guarded_update_does_not_overwrite_concurrent_tax_id(
        self,
    ):
        from sotrama.migrations.company import migrate_legacy_company_nif

        rows = [frappe._dict(name="SOTRAMA", custom_nif="123456789", tax_id=None)]
        with (
            patch(
                "sotrama.migrations.company.frappe.db.table_exists", return_value=True
            ),
            patch(
                "sotrama.migrations.company.frappe.db.get_value",
                side_effect=[
                    frappe._dict(
                        name="Company-custom_nif",
                        module="Sotrama",
                        is_system_generated=1,
                        description="",
                        fieldtype="Data",
                    ),
                    frappe._dict(tax_id="999999999", custom_nif="123456789"),
                ],
            ),
            patch("sotrama.migrations.company.frappe.db.has_column", return_value=True),
            patch(
                "sotrama.migrations.company.frappe.db.sql", side_effect=[rows, None]
            ) as sql,
            patch("sotrama.migrations.company.frappe.db.set_value") as set_value,
            patch("sotrama.migrations.company.frappe.log_error") as log_error,
        ):
            result = migrate_legacy_company_nif()

        self.assertEqual(result, {"copied": 0, "conflicts": 1, "skipped": 0})
        self.assertEqual(sql.call_count, 2)
        self.assertIn("TRIM(COALESCE(`tax_id`, '')) = ''", sql.call_args.args[0])
        set_value.assert_not_called()
        log_error.assert_called_once()
        self.assertIn("999999999", log_error.call_args.kwargs["message"])

    def test_legacy_company_nif_does_not_hide_when_legacy_value_changes_concurrently(
        self,
    ):
        from sotrama.migrations.company import migrate_legacy_company_nif

        rows = [frappe._dict(name="SOTRAMA", custom_nif="123456789", tax_id=None)]
        with (
            patch(
                "sotrama.migrations.company.frappe.db.table_exists", return_value=True
            ),
            patch(
                "sotrama.migrations.company.frappe.db.get_value",
                side_effect=[
                    frappe._dict(
                        name="Company-custom_nif",
                        module="Sotrama",
                        is_system_generated=1,
                        description="",
                        fieldtype="Data",
                    ),
                    frappe._dict(tax_id=None, custom_nif="987654321"),
                ],
            ),
            patch("sotrama.migrations.company.frappe.db.has_column", return_value=True),
            patch("sotrama.migrations.company.frappe.db.sql", side_effect=[rows, None]),
            patch("sotrama.migrations.company.frappe.log_error") as log_error,
        ):
            result = migrate_legacy_company_nif()

        self.assertEqual(result, {"copied": 0, "conflicts": 0, "skipped": 1})
        log_error.assert_not_called()

    def test_legacy_company_nif_is_hidden_only_after_conflict_free_owned_migration(
        self,
    ):
        from sotrama.migrations.company import hide_managed_legacy_company_nif

        with (
            patch(
                "sotrama.migrations.company.frappe.db.table_exists", return_value=True
            ),
            patch("sotrama.migrations.company.frappe.db.has_column", return_value=True),
            patch(
                "sotrama.migrations.company.frappe.db.get_value",
                return_value=frappe._dict(
                    name="Company-custom_nif",
                    module="Sotrama",
                    is_system_generated=1,
                    description="",
                    fieldtype="Data",
                    hidden=0,
                ),
            ),
            patch("sotrama.migrations.company.frappe.db.set_value") as set_value,
            patch("sotrama.migrations.company.frappe.clear_cache") as clear_cache,
        ):
            hidden = hide_managed_legacy_company_nif(
                {"copied": 1, "conflicts": 0, "skipped": 0}
            )

        self.assertTrue(hidden)
        set_value.assert_called_once_with(
            "Custom Field", "Company-custom_nif", "hidden", 1, update_modified=False
        )
        clear_cache.assert_called_once_with(doctype="Company")

        with patch("sotrama.migrations.company.frappe.db.set_value") as set_value:
            self.assertFalse(
                hide_managed_legacy_company_nif(
                    {"copied": 0, "conflicts": 1, "skipped": 0}
                )
            )
            self.assertFalse(
                hide_managed_legacy_company_nif(
                    {"copied": 0, "conflicts": 0, "skipped": 1}
                )
            )
        set_value.assert_not_called()

    def test_optional_company_fields_are_not_imported_as_fixtures(self):
        fixtures = frappe.get_hooks("fixtures", app_name="sotrama")
        self.assertFalse(
            any(
                (fixture.get("dt") if isinstance(fixture, dict) else fixture)
                in {"Custom Field", "Property Setter"}
                for fixture in fixtures
            ),
            "Company Custom Fields and standard DocType Property Setters must not be imported as fixtures.",
        )

    def test_company_form_does_not_load_legacy_nif_alias_script(self):
        doctype_js = frappe.get_hooks("doctype_js", app_name="sotrama")
        self.assertNotIn("Company", doctype_js)


class TestSotramaNavigation(IntegrationTestCase):
    """Ensure app, sidebar, dock, and workspace navigation stay consistent."""

    def test_app_is_registered_on_the_apps_screen(self):
        app_entry = frappe.get_hooks("add_to_apps_screen", app_name="sotrama")[0]
        self.assertEqual(app_entry["name"], "sotrama")
        self.assertEqual(app_entry["title"], "Sotrama")
        self.assertEqual(app_entry["route"], "/desk/sotrama")
        self.assertEqual(
            app_entry["has_permission"], "sotrama.permissions.has_app_permission"
        )

    def test_standard_desktop_navigation_includes_the_overview_module(self):
        from sotrama.config.desktop import get_data

        modules = {entry["module_name"] for entry in get_data()}
        self.assertEqual(modules, {"Sotrama", "TP"})
        module = frappe.get_doc("Module Def", "Sotrama")
        self.assertEqual(module.app_name, "sotrama")
        self.assertFalse(module.custom)
        sidebar = frappe.get_doc("Sidebar", "Sotrama")
        self.assertTrue(
            any(item.link_to == "Sotrama Settings" for item in sidebar.items)
        )
        dock = frappe.get_doc("Dock", {"app": "sotrama", "standard": 1})
        self.assertEqual(
            {(item.link_type, item.link_to) for item in dock.items},
            {
                ("Workspace", "Sotrama"),
                ("Workspace", "Sotrama Fleet"),
            },
        )

    def test_before_install_repairs_only_unplaced_sotrama_modules(self):
        from sotrama.setup.install import repair_orphaned_module_definitions

        with (
            patch(
                "sotrama.setup.install.frappe.get_module_list", return_value=["Sotrama"]
            ),
            patch("sotrama.setup.install.frappe.db.table_exists", return_value=True),
            patch(
                "sotrama.setup.install.frappe.db.get_value",
                return_value=frappe._dict(app_name=None, custom=None),
            ),
            patch("sotrama.setup.install.frappe.db.delete") as delete,
        ):
            repair_orphaned_module_definitions()

        delete.assert_called_once_with("Module Def", {"name": "Sotrama"})

    def test_before_install_removes_existing_sotrama_module_for_installer_recreation(
        self,
    ):
        from sotrama.setup.install import repair_orphaned_module_definitions

        with (
            patch(
                "sotrama.setup.install.frappe.get_module_list", return_value=["Sotrama"]
            ),
            patch("sotrama.setup.install.frappe.db.table_exists", return_value=True),
            patch(
                "sotrama.setup.install.frappe.db.get_value",
                return_value=frappe._dict(app_name="sotrama", custom=0),
            ),
            patch("sotrama.setup.install.frappe.db.delete") as delete,
        ):
            repair_orphaned_module_definitions()

        delete.assert_called_once_with("Module Def", {"name": "Sotrama"})

    def test_legacy_localization_patch_deletes_only_standard_navigation(self):
        from sotrama.migrations.navigation import (
            remove_legacy_algerian_localization_workspace as execute,
        )

        workspace = Mock()
        with (
            patch("frappe.db.exists", return_value=True),
            patch(
                "frappe.db.get_value",
                side_effect=[
                    frappe._dict(module="Algerian Localization", standard=1),
                    frappe._dict(module="Algerian Localization", standard=1),
                    frappe._dict(app_name="sotrama", custom=0),
                ],
            ),
            patch("frappe.get_doc", return_value=workspace),
            patch(
                "frappe.get_all",
                side_effect=[["Algerian Localization Custom Sidebar"], []],
            ),
            patch("frappe.delete_doc") as delete_doc,
        ):
            execute()

        workspace.drop_sidebar_rows.assert_called_once_with()
        workspace.delete_desktop_icon.assert_called_once_with()
        self.assertEqual(
            [call.args[:2] for call in delete_doc.call_args_list],
            [
                ("Custom Workspace", "Algerian Localization"),
                ("Workspace", "Algerian Localization"),
                ("Sidebar", "Algerian Localization"),
                ("Custom Sidebar", "Algerian Localization Custom Sidebar"),
                ("Module Def", "Algerian Localization"),
            ],
        )
        self.assertTrue(delete_doc.call_args_list[1].kwargs["ignore_on_trash"])

        with (
            patch("frappe.db.exists", return_value=True),
            patch(
                "frappe.db.get_value",
                side_effect=[
                    frappe._dict(module="Algerian Localization", standard=0),
                    frappe._dict(module="Another Module", standard=1),
                    frappe._dict(app_name="erpnext", custom=0),
                ],
            ),
            patch("frappe.get_all", return_value=[]),
            patch("frappe.delete_doc") as delete_doc,
        ):
            execute()

        delete_doc.assert_not_called()

    def test_before_install_removes_sotrama_module_with_null_custom_flag_for_recreation(
        self,
    ):
        from sotrama.setup.install import repair_orphaned_module_definitions

        with (
            patch(
                "sotrama.setup.install.frappe.get_module_list", return_value=["Sotrama"]
            ),
            patch("sotrama.setup.install.frappe.db.table_exists", return_value=True),
            patch(
                "sotrama.setup.install.frappe.db.get_value",
                return_value=frappe._dict(app_name="sotrama", custom=None),
            ),
            patch("sotrama.setup.install.frappe.db.delete") as delete,
        ):
            repair_orphaned_module_definitions()

        delete.assert_called_once_with("Module Def", {"name": "Sotrama"})

    def test_before_install_does_not_claim_another_apps_module(self):
        from sotrama.setup.install import repair_orphaned_module_definitions

        with (
            patch(
                "sotrama.setup.install.frappe.get_module_list", return_value=["Sotrama"]
            ),
            patch("sotrama.setup.install.frappe.db.table_exists", return_value=True),
            patch(
                "sotrama.setup.install.frappe.db.get_value",
                return_value=frappe._dict(app_name="erpnext", custom=0),
            ),
            patch("sotrama.setup.install.frappe.db.delete") as delete,
            self.assertRaises(frappe.ValidationError),
        ):
            repair_orphaned_module_definitions()

        delete.assert_not_called()

    def test_before_install_leaves_custom_module_definitions_for_frappe(self):
        from sotrama.setup.install import repair_orphaned_module_definitions

        with (
            patch(
                "sotrama.setup.install.frappe.get_module_list", return_value=["Sotrama"]
            ),
            patch("sotrama.setup.install.frappe.db.table_exists", return_value=True),
            patch(
                "sotrama.setup.install.frappe.db.get_value",
                return_value=frappe._dict(app_name=None, custom=1),
            ),
            patch("sotrama.setup.install.frappe.db.delete") as delete,
        ):
            repair_orphaned_module_definitions()

        delete.assert_not_called()

    def test_public_works_designations_are_unique_and_use_standard_hrms_master(self):
        from sotrama.setup import (
            PUBLIC_WORKS_DESIGNATIONS,
            _designation_name_key,
            ensure_public_works_designations,
        )

        names = list(PUBLIC_WORKS_DESIGNATIONS)
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(names), 202)
        self.assertTrue(all(name == name.strip() and name for name in names))
        self.assertEqual(
            _designation_name_key("Gérant"), _designation_name_key("GERANT")
        )

        created = ensure_public_works_designations()
        try:
            self.assertTrue(
                all(frappe.db.exists("Designation", name) for name in created)
            )
            if frappe.get_meta("Designation").has_field("description"):
                self.assertTrue(
                    all(
                        not frappe.db.get_value("Designation", name, "description")
                        for name in created
                    )
                )
            self.assertEqual(ensure_public_works_designations(), [])
        finally:
            for name in created:
                if frappe.db.exists("Designation", name):
                    frappe.delete_doc("Designation", name, ignore_permissions=True)

    def test_designation_seed_respects_existing_case_and_accent_variants(self):
        from sotrama.setup import ensure_public_works_designations

        existing = frappe.get_doc(
            {"doctype": "Designation", "designation_name": "GERANT"}
        ).insert(ignore_permissions=True)
        try:
            with patch("sotrama.setup.masters.PUBLIC_WORKS_DESIGNATIONS", ("Gérant",)):
                self.assertEqual(ensure_public_works_designations(), [])
        finally:
            frappe.delete_doc("Designation", existing.name, ignore_permissions=True)

    def test_fleet_dock_sidebar_and_workspace_are_installed(self):
        self.assertTrue(frappe.db.exists("Dock", {"app": "sotrama", "standard": 1}))
        self.assertTrue(frappe.db.exists("Sidebar", "TP"))
        self.assertTrue(frappe.db.exists("Workspace", "Sotrama Fleet"))
        self.assertFalse(frappe.db.exists("Module Def", "Algerian Localization"))
        self.assertFalse(frappe.db.exists("Sidebar", "Algerian Localization"))
        self.assertFalse(frappe.db.exists("Workspace", "Algerian Localization"))
        self.assertFalse(frappe.db.exists("Custom Workspace", "Algerian Localization"))
        self.assertTrue(frappe.db.exists("Workspace", "Sotrama"))
        app_workspace = frappe.get_doc("Workspace", "Sotrama")
        self.assertEqual(
            {item.link_to for item in app_workspace.links if item.type == "Link"},
            {"Company", "Designation", "Sotrama Settings", "TP Settings"},
            (
                "The central workspace links only to standard DocTypes; "
                "permissions remain on each target."
            ),
        )
        self.assertTrue(
            all(
                item.link_type in {"DocType", "Page", "Report"}
                for item in app_workspace.links
                if item.type == "Link"
            )
        )
        app_blocks = json.loads(app_workspace.content or "[]")
        self.assertEqual(
            {
                block.get("data", {}).get("card_name")
                for block in app_blocks
                if block.get("type") == "card"
            },
            {"Company & HR Setup", "Fleet Configuration"},
        )
        self.assertTrue(
            all(
                row.description
                for row in app_workspace.links
                if row.type == "Card Break"
            )
        )
        workspace = frappe.get_doc("Workspace", "Sotrama Fleet")
        blocks = json.loads(workspace.content or "[]")
        card_names = {
            block.get("data", {}).get("number_card_name")
            for block in blocks
            if block.get("type") == "number_card"
        }
        self.assertEqual(
            card_names,
            {"Active Vehicles", "Vehicles Out of Service", "Active Maintenance Plans"},
        )
        fleet_card_names = {
            block.get("data", {}).get("card_name")
            for block in blocks
            if block.get("type") == "card"
        }
        self.assertEqual(
            fleet_card_names,
            {
                "Fleet Operations",
                "Maintenance & Safety",
                "Reports & Analysis",
                "Setup & Masters",
            },
        )
        self.assertTrue(all(block.get("id") for block in blocks))
        for card_name in card_names:
            self.assertTrue(
                frappe.db.exists("Number Card", card_name),
                f"Missing Number Card: {card_name}",
            )

        sidebar = frappe.get_doc("Sidebar", "TP")
        self.assertFalse(any(item.link_to == "TP Settings" for item in sidebar.items))
        self.assertTrue(
            any(
                item.link_type == "Workspace"
                and item.link_to == "Fleet Management Reports"
                for item in sidebar.items
            )
        )
        reports_workspace = frappe.get_doc("Workspace", "Fleet Management Reports")
        reports_blocks = json.loads(reports_workspace.content or "[]")
        self.assertEqual(
            {
                block.get("data", {}).get("card_name")
                for block in reports_blocks
                if block.get("type") == "card"
            },
            {"Fleet Analysis"},
        )
        self.assertTrue(
            any(
                row.type == "Card Break" and row.description
                for row in reports_workspace.links
            )
        )
        self.assertFalse(any(item.link_to == "TP Settings" for item in workspace.links))
        self.assertEqual(
            {row.role for row in workspace.roles},
            {"System Manager", "Fleet Manager", "Workshop"},
        )

        app_dock = frappe.get_doc("Dock", {"app": "sotrama", "standard": 1})
        self.assertEqual(
            {(item.link_type, item.link_to) for item in app_dock.items},
            {
                ("Workspace", "Sotrama"),
                ("Workspace", "Sotrama Fleet"),
            },
        )


class TestSotramaCompanySetup(IntegrationTestCase):
    """Verify company defaults, BTPH setup, and fleet role profiles."""

    def test_sotrama_settings_keep_company_toggle_and_explicit_btph_import_action(self):
        meta = frappe.get_meta("Sotrama Settings", cached=False)
        self.assertIsNone(meta.get_field("add_public_works_designations"))
        catalogue = meta.get_field("section_public_works_designations")
        self.assertIn("202-title", catalogue.description)
        self.assertIn("Only missing", catalogue.description)
        # The print-template metadata section is deliberately System Manager only,
        # so permlevel 1 exists; everything else must stay visible at permlevel 0.
        restricted = [
            permission for permission in meta.permissions if permission.permlevel == 1
        ]
        self.assertEqual({permission.role for permission in restricted}, {"System Manager"})
        self.assertEqual(
            {
                fieldname
                for fieldname in (
                    "tab_print_templates",
                    "section_print_templates",
                    "print_templates",
                )
                if meta.get_field(fieldname).permlevel != 1
            },
            set(),
        )

        company_field = meta.get_field("enable_algerian_company_fields")
        self.assertEqual(company_field.permlevel, 0)
        self.assertEqual(company_field.label, "Enable Algerian registration fields")
        self.assertIn("NIF", company_field.description)

        doctype_js = frappe.get_hooks("doctype_js", app_name="sotrama")
        self.assertIn("Sotrama Settings", doctype_js)
        self.assertTrue(
            (_sotrama_package_path() / "public/js/sotrama_settings.js").is_file()
        )

    def test_explicit_btph_job_title_action_requires_role_and_designation_create_permission(
        self,
    ):
        from sotrama.sotrama.doctype.sotrama_settings.sotrama_settings import (
            create_missing_public_works_designations,
        )

        with (
            patch(
                "sotrama.sotrama.doctype.sotrama_settings.sotrama_settings.frappe.only_for"
            ) as only_for,
            patch(
                "sotrama.sotrama.doctype.sotrama_settings.sotrama_settings.frappe.has_permission",
                return_value=True,
            ) as has_permission,
            patch(
                "sotrama.setup.ensure_public_works_designations",
                return_value=["TITLE-001"],
            ) as seed,
        ):
            result = create_missing_public_works_designations()

        self.assertEqual(result["created_count"], 1)
        self.assertEqual(result["created"], ["TITLE-001"])
        only_for.assert_called_once_with(["System Manager", "HR Manager"])
        has_permission.assert_called_once_with("Designation", "create", throw=True)
        seed.assert_called_once_with()

        with (
            patch(
                "sotrama.sotrama.doctype.sotrama_settings.sotrama_settings.frappe.only_for"
            ),
            patch(
                "sotrama.sotrama.doctype.sotrama_settings.sotrama_settings.frappe.has_permission",
                side_effect=frappe.PermissionError,
            ),
            patch("sotrama.setup.ensure_public_works_designations") as seed,
            self.assertRaises(frappe.PermissionError),
        ):
            create_missing_public_works_designations()
        seed.assert_not_called()

    def test_fleet_manager_role_profile_does_not_escalate_to_system_manager(self):
        profile = frappe.get_doc("Role Profile", "Fleet Manager")
        roles = {row.role for row in profile.roles}
        self.assertIn("Fleet Manager", roles)
        self.assertNotIn("System Manager", roles)

    def test_tp_settings_is_a_single_central_configuration(self):
        meta = frappe.get_meta("TP Settings", cached=False)
        self.assertTrue(meta.issingle)
        for fieldname in (
            "default_company",
            "default_company_classification",
            "default_department",
            "default_cost_center",
            "default_parts_warehouse",
            "require_employee_link",
            "require_active_employee_for_active_driver",
            "block_expired_driver_license",
            "block_expired_medical_certificate",
            "block_expired_safety_training",
            "require_professional_certificate_for_transport",
            "driver_document_alert_days",
            "vehicle_document_alert_days",
            "maintenance_due_alert_days",
            "company_defaults",
        ):
            self.assertIsNotNone(
                meta.get_field(fieldname), f"Missing TP setting: {fieldname}"
            )
        company_defaults_meta = frappe.get_meta("TP Company Defaults", cached=False)
        self.assertIsNotNone(company_defaults_meta.get_field("company_classification"))
        self.assertIsNone(
            company_defaults_meta.get_field("default_company_classification")
        )
        self.assertEqual(meta.get_field("block_expired_driver_license").default, "0")

        company_scoped_settings = (
            "default_company",
            "default_company_classification",
            "default_department",
            "default_cost_center",
            "default_parts_warehouse",
            "company_defaults",
        )
        for fieldname in company_scoped_settings:
            self.assertEqual(meta.get_field(fieldname).permlevel, 2)

        restricted_settings = (
            "require_employee_link",
            "require_active_employee_for_active_driver",
            "block_expired_medical_certificate",
            "block_expired_safety_training",
            "require_professional_certificate_for_transport",
        )
        for fieldname in restricted_settings:
            self.assertEqual(meta.get_field(fieldname).permlevel, 1)

        hr_permissions = [
            permission
            for permission in meta.permissions
            if permission.role == "HR Manager" and permission.permlevel == 1
        ]
        self.assertTrue(hr_permissions)
        self.assertTrue(hr_permissions[0].read)
        self.assertTrue(hr_permissions[0].write)

        system_permissions = [
            permission
            for permission in meta.permissions
            if permission.role == "System Manager" and permission.permlevel == 1
        ]
        self.assertTrue(system_permissions)
        self.assertTrue(system_permissions[0].read)
        self.assertTrue(system_permissions[0].write)

        system_level_two = [
            permission
            for permission in meta.permissions
            if permission.role == "System Manager" and permission.permlevel == 2
        ]
        self.assertTrue(system_level_two)
        self.assertTrue(system_level_two[0].read)
        self.assertTrue(system_level_two[0].write)

        fleet_permissions = [
            permission
            for permission in meta.permissions
            if permission.role == "Fleet Manager" and permission.permlevel == 1
        ]
        self.assertFalse(fleet_permissions)

        for role in ("Fleet Manager", "HR Manager", "Workshop"):
            self.assertFalse(
                any(
                    permission.role == role and permission.permlevel == 2
                    for permission in meta.permissions
                ),
                f"{role} must not read or write global per-Company defaults.",
            )

    def test_hidden_legacy_company_classification_defaults_do_not_block_settings(self):
        from sotrama.tp.doctype.tp_settings.tp_settings import TPSettings

        settings = frappe.new_doc("TP Settings")
        settings.default_company_classification = "LEGACY-EXPIRED-CLASSIFICATION"
        with (
            patch.object(settings, "_validate_company_defaults_permissions"),
            patch.object(settings, "_validate_company_defaults"),
        ):
            settings.validate()

        row = frappe._dict(
            company="COMPANY-A",
            active=1,
            company_classification="LEGACY-EXPIRED-CLASSIFICATION",
            idx=1,
        )
        TPSettings._validate_company_defaults(frappe._dict(company_defaults=[row]))

        company_defaults = frappe.get_meta("TP Company Defaults", cached=False)
        self.assertTrue(company_defaults.istable)
        for fieldname in (
            "company",
            "company_classification",
            "default_department",
            "default_cost_center",
            "default_parts_warehouse",
            "active",
        ):
            self.assertIsNotNone(company_defaults.get_field(fieldname))

    def test_default_department_must_be_an_enabled_department(self):
        settings = frappe.new_doc("TP Settings")
        settings.default_company = "SOTRAMA-TEST-COMPANY"
        settings.default_department = "RETIRED-DEPARTMENT"

        def validate_with(disabled):
            def get_value(doctype, name=None, fields=None, **kwargs):
                self.assertEqual(
                    (doctype, name), ("Department", "RETIRED-DEPARTMENT")
                )
                if kwargs.get("as_dict"):
                    return frappe._dict(
                        company=settings.default_company, disabled=disabled
                    )
                return settings.default_company

            with (
                patch.object(settings, "_validate_company_defaults_permissions"),
                patch.object(settings, "_validate_company_defaults"),
                patch(
                    "sotrama.tp.doctype.tp_settings.tp_settings.frappe.db.get_value",
                    side_effect=get_value,
                ),
            ):
                settings.validate()

        validate_with(0)
        with self.assertRaises(frappe.ValidationError):
            validate_with(1)

    def test_company_defaults_rows_must_use_an_enabled_department(self):
        from sotrama.tp.doctype.tp_settings.tp_settings import TPSettings

        def validate_row(disabled):
            row = frappe._dict(
                company="SOTRAMA-TEST-COMPANY",
                active=1,
                default_department="RETIRED-DEPARTMENT",
                idx=1,
            )

            def get_value(doctype, name=None, fields=None, **kwargs):
                self.assertEqual(
                    (doctype, name), ("Department", "RETIRED-DEPARTMENT")
                )
                if kwargs.get("as_dict"):
                    return frappe._dict(company=row.company, disabled=disabled)
                return row.company

            with patch(
                "sotrama.tp.doctype.tp_settings.tp_settings.frappe.db.get_value",
                side_effect=get_value,
            ):
                TPSettings._validate_company_defaults(
                    frappe._dict(company_defaults=[row])
                )

        validate_row(0)
        with self.assertRaises(frappe.ValidationError):
            validate_row(1)

    def test_fleet_doctypes_have_distinct_icons(self):
        doctypes = frappe.get_all(
            "DocType",
            filters={"module": "TP", "istable": 0},
            fields=["name", "icon"],
        )
        icons = {doctype.name: doctype.icon for doctype in doctypes}
        self.assertTrue(all(icons.values()), icons)
        self.assertEqual(len(set(icons.values())), len(icons), icons)


class TestSotramaCustomFields(IntegrationTestCase):
    """Verify optional Company fields are opt-in and never overwrite site fields."""

    def test_company_fields_are_opt_in_and_reuse_erpnext_tax_id(self):
        from sotrama.setup import company as hooks

        settings_meta = frappe.get_meta("Sotrama Settings", cached=False)
        self.assertTrue(settings_meta.issingle)
        self.assertIsNotNone(settings_meta.get_field("enable_algerian_company_fields"))
        permissions = {row.role: row for row in settings_meta.permissions}
        self.assertTrue(permissions["System Manager"].write)
        self.assertTrue(permissions["Accounts Manager"].read)
        self.assertFalse(permissions["Accounts Manager"].write)

        definitions = hooks.get_custom_fields()["Company"]
        fieldnames = {field["fieldname"] for field in definitions}
        self.assertIn("custom_article_imposition", fieldnames)
        self.assertIn("custom_nis", fieldnames)
        self.assertIn("custom_rc", fieldnames)
        self.assertIn("custom_capital_social", fieldnames)
        self.assertNotIn("custom_nif", fieldnames)
        self.assertTrue(all(field.get("depends_on") for field in definitions))
        self.assertTrue(all(field["module"] == "Custom" for field in definitions))
        self.assertTrue(
            all(
                hooks.COMPANY_FIELD_OWNERSHIP_MARKER in field["description"]
                for field in definitions
            )
        )

    def test_migration_does_not_create_company_fields_when_setting_is_disabled(self):
        from sotrama.setup import company as hooks

        with (
            patch.object(hooks.frappe.db, "exists", return_value=True),
            patch.object(hooks.frappe.db, "get_single_value", return_value=0),
            patch.object(hooks, "_set_company_fields_hidden") as hide_fields,
            patch.object(hooks, "enable_algerian_company_fields") as enable_fields,
        ):
            hooks.sync_company_fields()

        hide_fields.assert_called_once_with(True)
        enable_fields.assert_not_called()

    def test_migration_does_not_create_company_fields_when_settings_doctype_is_missing(
        self,
    ):
        from sotrama.setup import company as hooks

        with (
            patch.object(hooks.frappe.db, "exists", return_value=False),
            patch.object(hooks, "enable_algerian_company_fields") as enable_fields,
            patch.object(hooks, "_set_company_fields_hidden") as hide_fields,
        ):
            hooks.sync_company_fields()

        enable_fields.assert_not_called()
        hide_fields.assert_not_called()

    def test_enabling_creates_only_missing_fields_without_overwriting_existing_fields(
        self,
    ):
        from sotrama.setup import company as hooks

        with (
            patch.object(hooks.frappe.db, "get_value", return_value=None),
            patch.object(hooks.frappe, "get_all", return_value=[]),
            patch.object(hooks, "create_custom_fields") as create_fields,
            patch.object(hooks, "_set_company_fields_hidden") as reveal_fields,
        ):
            hooks.enable_algerian_company_fields()

        create_fields.assert_called_once_with(hooks.get_custom_fields(), update=False)
        reveal_fields.assert_called_once_with(False)

    def test_legacy_generated_fields_receive_only_missing_country_metadata(self):
        from sotrama.setup import company as hooks

        fields = [
            frappe._dict(
                {
                    "name": "Company-custom_article_imposition",
                    "fieldname": "custom_article_imposition",
                    "module": "Sotrama",
                    "description": "Fiscal article",
                    "is_system_generated": 1,
                    "depends_on": None,
                    "insert_after": "custom_nif",
                }
            ),
            frappe._dict(
                {
                    "name": "Company-custom_nis",
                    "fieldname": "custom_nis",
                    "module": "Custom",
                    "description": hooks.COMPANY_FIELD_OWNERSHIP_MARKER,
                    "is_system_generated": 1,
                    "depends_on": "eval:doc.country == 'Algeria'",
                    "insert_after": "custom_algerian_registration_column_break",
                }
            ),
        ]
        with (
            patch.object(hooks.frappe, "get_all", return_value=fields) as get_all,
            patch.object(hooks.frappe.db, "set_value") as set_value,
            patch.object(hooks.frappe, "clear_cache") as clear_cache,
        ):
            hooks._detach_legacy_module_fields()

        self.assertEqual(get_all.call_args.kwargs["filters"]["dt"], "Company")
        updates = {call.args[1]: call.args[2] for call in set_value.call_args_list}
        self.assertEqual(
            updates["Company-custom_article_imposition"],
            {
                "module": "Custom",
                "description": f"Fiscal article {hooks.COMPANY_FIELD_OWNERSHIP_MARKER}",
                "depends_on": 'eval:doc.country=="Algeria"',
                "insert_after": "custom_sotrama_algerian_registration_section",
            },
        )
        self.assertNotIn("Company-custom_nis", updates)
        self.assertTrue(
            all(
                call.kwargs["update_modified"] is False
                for call in set_value.call_args_list
            )
        )
        clear_cache.assert_called_once_with(doctype="Company")

    def test_enabling_refuses_to_change_a_legacy_fieldtype(self):
        from sotrama.setup import company as hooks

        legacy_field = frappe._dict(
            {
                "name": "Company-custom_capital_social",
                "fieldtype": "Data",
                "module": "Sotrama",
                "is_system_generated": 1,
            }
        )

        def get_value(doctype, filters, *args, **kwargs):
            return (
                legacy_field
                if filters.get("fieldname") == "custom_capital_social"
                else None
            )

        with (
            patch.object(hooks.frappe.db, "get_value", side_effect=get_value),
            patch.object(hooks, "create_custom_fields") as create_fields,
            self.assertRaises(frappe.ValidationError),
        ):
            hooks.enable_algerian_company_fields()

        create_fields.assert_not_called()

    def test_enabling_refuses_to_take_over_a_field_owned_by_another_module(self):
        from sotrama.setup import company as hooks

        foreign_field = frappe._dict(
            {
                "name": "Company-custom_nis",
                "fieldtype": "Data",
                "module": "Accounts",
            }
        )

        def get_value(doctype, filters, *args, **kwargs):
            return foreign_field if filters.get("fieldname") == "custom_nis" else None

        with (
            patch.object(hooks.frappe.db, "get_value", side_effect=get_value),
            patch.object(hooks, "create_custom_fields") as create_fields,
            self.assertRaises(frappe.ValidationError),
        ):
            hooks.enable_algerian_company_fields()

        create_fields.assert_not_called()

    def test_enabling_refuses_to_take_over_a_manually_created_sotrama_field(self):
        from sotrama.setup import company as hooks

        manual_field = frappe._dict(
            {
                "name": "Company-custom_nis",
                "fieldtype": "Data",
                "module": "Sotrama",
                "is_system_generated": 0,
            }
        )

        def get_value(doctype, filters, *args, **kwargs):
            return manual_field if filters.get("fieldname") == "custom_nis" else None

        with (
            patch.object(hooks.frappe.db, "get_value", side_effect=get_value),
            patch.object(hooks, "create_custom_fields") as create_fields,
            self.assertRaises(frappe.ValidationError),
        ):
            hooks.enable_algerian_company_fields()

        create_fields.assert_not_called()

    def test_enabling_recognizes_system_generated_fields_preserved_in_custom_module(
        self,
    ):
        from sotrama.setup import company as hooks

        preserved_field = frappe._dict(
            {
                "name": "Company-custom_nis",
                "fieldtype": "Data",
                "module": "Custom",
                "is_system_generated": 1,
                "description": hooks.COMPANY_FIELD_OWNERSHIP_MARKER,
            }
        )

        def get_value(doctype, filters, *args, **kwargs):
            if filters.get("module") == "Sotrama":
                return None
            return preserved_field if filters.get("fieldname") == "custom_nis" else None

        with (
            patch.object(hooks.frappe.db, "get_value", side_effect=get_value),
            patch.object(hooks.frappe, "get_all", return_value=[]),
            patch.object(hooks, "create_custom_fields") as create_fields,
            patch.object(hooks, "_set_company_fields_hidden") as reveal_fields,
        ):
            hooks.enable_algerian_company_fields()

        create_fields.assert_called_once_with(hooks.get_custom_fields(), update=False)
        reveal_fields.assert_called_once_with(False)

    def test_enabling_does_not_claim_an_unmarked_generated_custom_field(self):
        from sotrama.setup import company as hooks

        foreign_field = frappe._dict(
            {
                "name": "Company-custom_nis",
                "fieldtype": "Data",
                "module": "Custom",
                "is_system_generated": 1,
                "description": "Generated by another app.",
            }
        )

        def get_value(doctype, filters, *args, **kwargs):
            return foreign_field if filters.get("fieldname") == "custom_nis" else None

        with (
            patch.object(hooks.frappe.db, "get_value", side_effect=get_value),
            patch.object(hooks, "create_custom_fields") as create_fields,
            self.assertRaises(frappe.ValidationError),
        ):
            hooks.enable_algerian_company_fields()

        create_fields.assert_not_called()

    def test_enabling_refuses_unowned_legacy_nif_field(self):
        from sotrama.setup import company as hooks

        manual_nif = frappe._dict(
            {
                "name": "Company-custom_nif",
                "fieldtype": "Data",
                "module": "Custom",
                "is_system_generated": 0,
                "description": "Created manually.",
            }
        )

        def get_value(doctype, filters, *args, **kwargs):
            return manual_nif if filters.get("fieldname") == "custom_nif" else None

        with (
            patch.object(hooks.frappe.db, "get_value", side_effect=get_value),
            patch.object(hooks, "create_custom_fields") as create_fields,
            self.assertRaises(frappe.ValidationError),
        ):
            hooks.enable_algerian_company_fields()

        create_fields.assert_not_called()

    def test_uninstall_detaches_company_fields_instead_of_deleting_them(self):
        from sotrama import permissions
        from sotrama.setup import uninstall as hooks

        fields = [
            frappe._dict(
                {
                    "name": "Company-custom_nif",
                    "fieldname": "custom_nif",
                    "module": "Sotrama",
                    "description": "Legacy NIF",
                    "is_system_generated": 1,
                }
            ),
            frappe._dict(
                {
                    "name": "Company-custom_algerian_registration_section",
                    "fieldname": "custom_algerian_registration_section",
                    "module": "Sotrama",
                    "description": "Legacy section",
                    "is_system_generated": 1,
                }
            ),
            frappe._dict(
                {
                    "name": "Company-custom_nis",
                    "fieldname": "custom_nis",
                    "module": "Sotrama",
                    "description": "NIS field",
                    "is_system_generated": 1,
                }
            ),
            frappe._dict(
                {
                    "name": "Company-custom_capital_social",
                    "fieldname": "custom_capital_social",
                    "module": "Sotrama",
                    "description": "Capital field",
                    "is_system_generated": 1,
                }
            ),
            frappe._dict(
                {
                    "name": "Company-custom_rc",
                    "fieldname": "custom_rc",
                    "module": "Sotrama",
                    "description": "User-managed RC field",
                    "is_system_generated": 0,
                }
            ),
        ]
        # preserve_company_fields_on_uninstall calls frappe.get_all twice:
        # 1. For Custom Field query (returns fields)
        # 2. Inside migrate_fleet_attachments_private (returns empty list)
        get_all_side_effect = [fields, []]
        with (
            patch.object(
                hooks.frappe.db, "table_exists", return_value=True
            ) as table_exists,
            patch("frappe.get_all", side_effect=get_all_side_effect) as get_all,
            patch.object(hooks.frappe.db, "set_value") as set_value,
            patch.object(hooks.frappe, "clear_cache") as clear_cache,
            patch.object(
                permissions, "preserve_driver_file_privacy_on_uninstall"
            ) as preserve_driver_files,
            patch.object(
                permissions, "preserve_fleet_file_privacy_on_uninstall"
            ) as preserve_fleet_files,
        ):
            hooks.preserve_company_fields_on_uninstall()

        self.assertEqual(
            get_all.call_args_list[0].kwargs["filters"],
            {
                "dt": "Company",
                "fieldname": [
                    "in",
                    [
                        field["fieldname"]
                        for field in hooks.get_custom_fields()["Company"]
                    ]
                    + ["custom_nif", "custom_algerian_registration_section"],
                ],
            },
        )
        self.assertEqual(set_value.call_count, 5)
        table_exists.assert_called_once_with("Custom Field")
        for call_item in set_value.call_args_list:
            self.assertEqual(call_item.args[0], "Custom Field")
            name = call_item.args[1]
            values = call_item.args[2]
            self.assertEqual(values["module"], "Custom")
            if name == "Company-custom_rc":
                self.assertNotIn("hidden", values)
                self.assertNotIn("description", values)
            else:
                self.assertEqual(values["hidden"], 1)
                self.assertIn(
                    hooks.COMPANY_FIELD_OWNERSHIP_MARKER, values["description"]
                )
        self.assertTrue(
            all(
                call.kwargs["update_modified"] is False
                for call in set_value.call_args_list
            )
        )
        # clear_cache is called for Company (if fields changed) and for File (by file saves)
        self.assertEqual(clear_cache.call_count, 2)
        clear_cache.assert_any_call(doctype="Company")
        clear_cache.assert_any_call(doctype="File")
        preserve_driver_files.assert_called_once_with()
        preserve_fleet_files.assert_called_once_with()


    def test_uninstall_detaches_fleet_files_and_preserves_private_storage(self):
        from sotrama.permissions import preserve_fleet_file_privacy_on_uninstall

        file_doc = frappe._dict(
            name="FILE-FLEET-UNINSTALL",
            attached_to_doctype="Fleet Vehicle",
            attached_to_name="VEH-001",
            attached_to_field="documents",
            owner="fleet@example.invalid",
            is_private=1,
            file_url="/private/files/fleet.pdf",
            sotrama_private_fleet_attachment=1,
            flags=frappe._dict(),
            save=Mock(),
        )
        original_flag = frappe.flags.get("in_fleet_attachment_migration")
        with (
            patch(
                "sotrama.permissions.migrate_fleet_attachments_private"
            ) as migrate,
            patch(
                "frappe.get_all",
                return_value=[frappe._dict(name=file_doc.name)],
            ) as get_all,
            patch("frappe.get_doc", return_value=file_doc),
            patch("sotrama.permissions._redact_driver_attachment_comments") as redact,
            patch("sotrama.permissions._clear_attached_file_field") as clear_field,
            patch(
                "sotrama.permissions._remove_private_driver_file_shares"
            ) as remove_shares,
        ):
            preserve_fleet_file_privacy_on_uninstall()

        migrate.assert_called_once_with()
        get_all.assert_called_once_with(
            "File",
            filters={"sotrama_private_fleet_attachment": 1},
            fields=["name"],
            limit=0,
        )
        redact.assert_called_once()
        clear_field.assert_called_once_with(file_doc)
        remove_shares.assert_called_once_with(file_doc.name)
        self.assertIsNone(file_doc.attached_to_doctype)
        self.assertIsNone(file_doc.attached_to_name)
        self.assertIsNone(file_doc.attached_to_field)
        self.assertEqual(file_doc.owner, "Administrator")
        self.assertEqual(file_doc.is_private, 1)
        self.assertEqual(file_doc.sotrama_private_fleet_attachment, 1)
        file_doc.save.assert_called_once_with(ignore_permissions=True)
        self.assertEqual(
            frappe.flags.get("in_fleet_attachment_migration"), original_flag
        )


class TestStockEntryDocumentFields(IntegrationTestCase):
    """Stock voucher fields are provisioned explicitly and remain Sotrama-owned."""

    def test_stock_entry_document_fields_are_created_and_idempotent(self):
        from sotrama.setup.stock_entry import (
            STOCK_ENTRY_FIELD_MARKER,
            ensure_stock_entry_document_fields,
        )

        ensure_stock_entry_document_fields()
        self.assertEqual(ensure_stock_entry_document_fields(), 0)

        fields = frappe.get_all(
            "Custom Field",
            filters={"dt": "Stock Entry", "fieldname": ["like", "sotrama_%"]},
            fields=["fieldname", "fieldtype", "module", "is_system_generated", "description", "depends_on"],
        )
        by_name = {field.fieldname: field for field in fields}
        expected = {
            "sotrama_document_details_section": "Section Break",
            "sotrama_depositor_name": "Data",
            "sotrama_depositor_function": "Data",
            "sotrama_recipient_name": "Data",
            "sotrama_recipient_function": "Data",
            "sotrama_storekeeper_name": "Data",
            "sotrama_storekeeper_function": "Data",
        }
        self.assertTrue(expected.keys() <= by_name.keys())
        for fieldname, fieldtype in expected.items():
            field = by_name[fieldname]
            self.assertEqual(field.fieldtype, fieldtype)
            self.assertEqual(field.module, "Custom")
            self.assertTrue(field.is_system_generated)
            self.assertIn(STOCK_ENTRY_FIELD_MARKER, field.description or "")

        self.assertEqual(
            by_name["sotrama_depositor_function"].depends_on,
            "eval:doc.purpose == 'Material Receipt'",
        )
        self.assertEqual(
            by_name["sotrama_recipient_function"].depends_on,
            "eval:doc.purpose == 'Material Issue' || doc.purpose == 'Material Transfer'",
        )

    def test_unowned_stock_entry_field_is_not_overwritten(self):
        from sotrama.setup import stock_entry

        existing = frappe._dict(
            {
                "name": "Stock Entry-sotrama_depositor_name",
                "fieldtype": "Data",
                "module": "Custom",
                "is_system_generated": 0,
                "description": "Created by another customization",
            }
        )
        with (
            patch.object(stock_entry.frappe.db, "exists", return_value=True),
            patch.object(stock_entry.frappe.db, "get_value", return_value=existing),
            patch.object(stock_entry, "create_custom_fields") as create_fields,
            self.assertRaises(frappe.ValidationError),
        ):
            stock_entry.ensure_stock_entry_document_fields()

        create_fields.assert_not_called()


class TestQualityProcedureProfileFields(IntegrationTestCase):
    """The process sheet extends ERPNext Quality Management without duplicating it."""

    def test_quality_procedure_profile_fields_are_created_and_idempotent(self):
        from sotrama.setup.quality import (
            QUALITY_PROCESS_FIELD_MARKER,
            ensure_quality_procedure_profile_fields,
        )

        ensure_quality_procedure_profile_fields()
        self.assertEqual(ensure_quality_procedure_profile_fields(), 0)

        expected = {
            "Quality Procedure": {
                "sotrama_company": "Link",
                "sotrama_process_profile_section": "Section Break",
                "sotrama_process_purpose": "Small Text",
                "sotrama_process_scope": "Small Text",
                "sotrama_process_interfaces": "Small Text",
                "sotrama_process_downstream_interfaces": "Small Text",
                "sotrama_process_profile_column_break": "Column Break",
                "sotrama_process_resources": "Small Text",
                "sotrama_process_inputs": "Small Text",
                "sotrama_process_outputs": "Small Text",
                "sotrama_process_documented_information": "Small Text",
                "sotrama_process_references": "Small Text",
            },
            "Quality Procedure Process": {
                "sotrama_responsible_function": "Data",
                "sotrama_related_documents": "Small Text",
            },
            "Quality Goal": {"sotrama_company": "Link"},
            "Quality Goal Objective": {"sotrama_formula": "Small Text"},
            "Quality Review": {"sotrama_company": "Link"},
            "Quality Review Objective": {"sotrama_actual_value": "Float"},
        }
        for doctype, expected_fields in expected.items():
            fields = frappe.get_all(
                "Custom Field",
                filters={"dt": doctype, "fieldname": ["in", list(expected_fields)]},
                fields=["fieldname", "fieldtype", "module", "is_system_generated", "description"],
            )
            by_name = {field.fieldname: field for field in fields}
            self.assertEqual(set(by_name), set(expected_fields))
            for fieldname, fieldtype in expected_fields.items():
                field = by_name[fieldname]
                self.assertEqual(field.fieldtype, fieldtype)
                self.assertEqual(field.module, "Custom")
                self.assertTrue(field.is_system_generated)
                self.assertIn(QUALITY_PROCESS_FIELD_MARKER, field.description or "")

        # Indicators, risks and actions continue to use the standard Quality links.
        procedure_meta = frappe.get_meta("Quality Procedure", cached=False)
        self.assertTrue(procedure_meta.has_field("process_owner"))
        self.assertTrue(procedure_meta.has_field("processes"))
        self.assertTrue(frappe.get_meta("Quality Goal", cached=False).has_field("procedure"))
        self.assertTrue(frappe.get_meta("Quality Action", cached=False).has_field("procedure"))
        self.assertTrue(frappe.get_meta("Quality Review Objective", cached=False).has_field("sotrama_actual_value"))

    def test_unowned_quality_procedure_field_is_not_overwritten(self):
        from sotrama.setup import quality

        existing = frappe._dict(
            {
                "name": "Quality Procedure-sotrama_process_purpose",
                "fieldtype": "Small Text",
                "module": "Custom",
                "is_system_generated": 0,
                "description": "Created by another customization",
            }
        )
        with (
            patch.object(quality.frappe.db, "exists", return_value=True),
            patch.object(quality.frappe.db, "get_value", return_value=existing),
            patch.object(quality, "create_custom_fields") as create_fields,
            self.assertRaises(frappe.ValidationError),
        ):
            quality.ensure_quality_procedure_profile_fields()

        create_fields.assert_not_called()
