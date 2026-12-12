"""Static conformance checks for Sotrama metadata and Frappe hook contracts.

These checks only read the repository, so they run in the fast static CI job
without a site or a database. Each rule mirrors how Frappe itself consumes the
record: ``DocType`` fields are read by ``frappe.model.meta`` and the hooks are
resolved by ``frappe.get_attr`` when the app is loaded.
"""

from __future__ import annotations

import ast
import json
import re
import tomllib
import unittest
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[2]
PACKAGE = Path(__file__).resolve().parents[1]

# frappe/model/df.py and the Desk field types supported by Frappe 16.
FRAPPE_FIELDTYPES = {
    "Attach",
    "Attach Image",
    "Autocomplete",
    "Barcode",
    "Button",
    "Check",
    "Code",
    "Color",
    "Column Break",
    "Currency",
    "Data",
    "Date",
    "Datetime",
    "Duration",
    "Dynamic Link",
    "Float",
    "Fold",
    "Geolocation",
    "Heading",
    "HTML",
    "HTML Editor",
    "Icon",
    "Image",
    "Int",
    "JSON",
    "Link",
    "Long Text",
    "Markdown Editor",
    "Password",
    "Percent",
    "Phone",
    "Read Only",
    "Rating",
    "Section Break",
    "Select",
    "Signature",
    "Small Text",
    "Sort Field",
    "Tab Break",
    "Table",
    "Table MultiSelect",
    "Text",
    "Text Editor",
    "Time",
    "Time Zone",
}
LAYOUT_FIELDTYPES = {
    "Column Break",
    "Fold",
    "Heading",
    "Section Break",
    "Tab Break",
}


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _frappe_scrub(value: str) -> str:
    """Mirror Frappe v16.63.1 frappe.scrub without importing Frappe in static CI."""
    return value.replace(" ", "_").replace("-", "_").lower()


def _doc_types() -> dict[str, tuple[Path, dict]]:
    records = {}
    for path in PACKAGE.rglob("*.json"):
        data = _load_json(path)
        if isinstance(data, dict) and data.get("doctype") == "DocType":
            records[data["name"]] = (path, data)
    return records


def _hooks() -> dict:
    tree = ast.parse((PACKAGE / "hooks.py").read_text(encoding="utf-8"))
    hooks = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            try:
                hooks[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                continue
    return hooks


def _module_file(module: str) -> Path | None:
    """Return the file Frappe would import for a dotted app module path."""
    relative = module.removeprefix("sotrama.").replace(".", "/")
    candidate = PACKAGE / f"{relative}.py"
    if candidate.is_file():
        return candidate
    package_entry = PACKAGE / relative / "__init__.py"
    return package_entry if package_entry.is_file() else None


def _find_function(path: Path, function: str) -> ast.FunctionDef | None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == function:
            return node
    # Follow package re-exports such as `from .documents import check_document_expiries`.
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.level and node.module:
            for alias in node.names:
                if (alias.asname or alias.name) != function:
                    continue
                sibling = path.parent / f"{node.module}.py"
                if sibling.is_file():
                    return _find_function(sibling, alias.name)
    return None


def _resolve_function(module: str, function: str) -> ast.FunctionDef | None:
    """Resolve a handler without importing it (the static job has no frappe)."""
    path = _module_file(module)
    return _find_function(path, function) if path else None


def _function_defined(module: str, function: str) -> bool:
    return _resolve_function(module, function) is not None


class TestDocTypeMetadata(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc_types = _doc_types()

    def test_every_doc_type_uses_supported_fieldtypes(self):
        for name, (path, record) in self.doc_types.items():
            with self.subTest(doctype=name):
                for field in record.get("fields") or []:
                    fieldtype = field.get("fieldtype")
                    self.assertIn(
                        fieldtype,
                        FRAPPE_FIELDTYPES,
                        f"{path}: {field.get('fieldname')} uses unknown fieldtype {fieldtype!r}",
                    )

    def test_fieldnames_are_unique_and_present(self):
        for name, (path, record) in self.doc_types.items():
            with self.subTest(doctype=name):
                seen = set()
                for field in record.get("fields") or []:
                    fieldname = field.get("fieldname")
                    if not fieldname:
                        self.assertIn(
                            field.get("fieldtype"),
                            LAYOUT_FIELDTYPES,
                            f"{path}: non-layout field without a fieldname",
                        )
                        continue
                    self.assertNotIn(fieldname, seen, f"{path}: duplicate fieldname {fieldname}")
                    seen.add(fieldname)

    def test_link_and_table_fields_declare_valid_targets(self):
        for name, (path, record) in self.doc_types.items():
            for field in record.get("fields") or []:
                fieldtype = field.get("fieldtype")
                options = field.get("options")
                with self.subTest(doctype=name, field=field.get("fieldname")):
                    if fieldtype in {"Link", "Table", "Table MultiSelect"}:
                        self.assertTrue(
                            options,
                            f"{path}: {field.get('fieldname')} is a {fieldtype} without options",
                        )
                    if fieldtype == "Table" and options in self.doc_types:
                        self.assertTrue(
                            self.doc_types[options][1].get("istable"),
                            f"{path}: Table target {options} is not a child table",
                        )
                    if fieldtype == "Dynamic Link":
                        self.assertTrue(
                            options,
                            f"{path}: {field.get('fieldname')} is a Dynamic Link without a fieldname option",
                        )

    def test_select_defaults_belong_to_their_options(self):
        for name, (path, record) in self.doc_types.items():
            for field in record.get("fields") or []:
                if field.get("fieldtype") != "Select" or not field.get("default"):
                    continue
                options = [
                    value.strip() for value in str(field.get("options") or "").split("\n") if value.strip()
                ]
                with self.subTest(doctype=name, field=field.get("fieldname")):
                    self.assertIn(
                        field["default"],
                        options,
                        f"{path}: default {field['default']!r} is not a Select option",
                    )

    def test_doc_type_configuration_references_real_fields(self):
        for name, (path, record) in self.doc_types.items():
            fieldnames = {
                field.get("fieldname") for field in record.get("fields") or [] if field.get("fieldname")
            }
            with self.subTest(doctype=name):
                for attribute in ("title_field", "image_field", "sort_field"):
                    value = record.get(attribute)
                    if value:
                        self.assertIn(value, fieldnames, f"{path}: {attribute} {value!r} does not exist")
                for token in str(record.get("search_fields") or "").replace(",", " ").split():
                    self.assertIn(
                        token,
                        fieldnames,
                        f"{path}: search_fields references missing field {token!r}",
                    )

    def test_child_tables_are_not_documents(self):
        for name, (path, record) in self.doc_types.items():
            if not record.get("istable"):
                continue
            with self.subTest(doctype=name):
                self.assertFalse(record.get("permissions"), f"{path}: child table has permissions")
                self.assertFalse(record.get("is_submittable"), f"{path}: child table is submittable")

    def test_submittable_doc_types_grant_submit_permission(self):
        for name, (path, record) in self.doc_types.items():
            if not record.get("is_submittable"):
                continue
            with self.subTest(doctype=name):
                self.assertTrue(
                    any(row.get("submit") for row in record.get("permissions") or []),
                    f"{path}: no role can submit a submittable DocType",
                )


class TestHookContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hooks = _hooks()
        cls.doc_types = _doc_types()

    def test_doc_events_point_to_callables_taking_doc_and_method(self):
        hooks = self.hooks.get("doc_events") or {}
        self.assertTrue(hooks)
        for doctype, events in hooks.items():
            for event, targets in events.items():
                for target in targets if isinstance(targets, list) else [targets]:
                    module, _, function = target.rpartition(".")
                    with self.subTest(doctype=doctype, event=event, target=target):
                        self.assertTrue(
                            _function_defined(module, function),
                            f"doc_events.{doctype}.{event} does not resolve to {target}",
                        )
                        args = _positional_argument_count(module, function)
                        self.assertIn(
                            args,
                            (1, 2),
                            f"{target} must accept (doc, method=None); found {args} positional arguments",
                        )

    def test_scheduler_events_resolve_to_zero_argument_functions(self):
        for frequency, targets in (self.hooks.get("scheduler_events") or {}).items():
            for target in targets:
                module, _, function = target.rpartition(".")
                with self.subTest(frequency=frequency, target=target):
                    self.assertTrue(_function_defined(module, function))
                    self.assertEqual(
                        _positional_argument_count(module, function),
                        0,
                        f"{target} runs without arguments",
                    )

    def test_permission_hooks_name_real_doc_types(self):
        for hook in ("has_permission", "permission_query_conditions"):
            for doctype, target in (self.hooks.get(hook) or {}).items():
                module, _, function = target.rpartition(".")
                with self.subTest(hook=hook, doctype=doctype):
                    self.assertTrue(_function_defined(module, function), f"{hook} target {target} is missing")

    def test_doctype_scripts_exist(self):
        for doctype, script in (self.hooks.get("doctype_js") or {}).items():
            with self.subTest(doctype=doctype):
                self.assertTrue(doctype in self.doc_types, f"doctype_js names unknown DocType {doctype}")
                self.assertTrue(
                    (PACKAGE / script).is_file(), f"doctype_js for {doctype} points to missing {script}"
                )

    def test_whitelisted_overrides_define_local_replacements(self):
        for method, target in (self.hooks.get("override_whitelisted_methods") or {}).items():
            module, _, function = target.rpartition(".")
            with self.subTest(method=method):
                self.assertTrue(
                    _function_defined(module, function),
                    f"override for {method} points to missing {target}",
                )

    def test_lifecycle_hooks_resolve(self):
        for hook in (
            "before_install",
            "after_install",
            "after_migrate",
            "before_uninstall",
            "add_to_apps_screen",
        ):
            value = self.hooks.get(hook)
            if not value:
                continue
            targets = []
            if isinstance(value, str):
                targets.append(value)
            elif isinstance(value, list):
                targets.extend(entry.get("has_permission") for entry in value if isinstance(entry, dict))
            for target in filter(None, targets):
                module, _, function = target.rpartition(".")
                with self.subTest(hook=hook):
                    self.assertTrue(_function_defined(module, function), f"{hook} target {target} is missing")

    def test_never_skip_patches_exist_in_patches_txt(self):
        patches = (PACKAGE / "patches.txt").read_text(encoding="utf-8")
        for target in self.hooks.get("never_skip_patches") or []:
            with self.subTest(target=target):
                self.assertIn(target, patches)

    def test_standard_document_renames_precede_model_sync_and_metadata_seeding_follows_it(self):
        patches = (PACKAGE / "patches.txt").read_text(encoding="utf-8")
        pre_sync, post_sync = patches.split("[post_model_sync]", maxsplit=1)
        rename_patch = "sotrama.patches.v1_6.rename_standard_document_names"
        seed_patch = "sotrama.patches.v1_6.seed_print_template_metadata"
        self.assertIn("[pre_model_sync]", pre_sync)
        self.assertIn(rename_patch, pre_sync)
        self.assertNotIn(seed_patch, pre_sync)
        self.assertIn(seed_patch, post_sync)
        self.assertIn(rename_patch, self.hooks["never_skip_patches"])
        self.assertIn(seed_patch, self.hooks["never_skip_patches"])

    def test_standard_document_rename_targets_match_exported_sources(self):
        source = ast.parse(_source("sotrama/patches/v1_6/rename_standard_document_names.py"))
        assignments = {
            node.targets[0].id: ast.literal_eval(node.value)
            for node in source.body
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in {"REPORT_RENAMES", "PRINT_FORMAT_RENAMES"}
        }
        report_names = {
            json.loads(path.read_text(encoding="utf-8"))["name"]
            for path in (PACKAGE / "tp/report").rglob("*.json")
            if json.loads(path.read_text(encoding="utf-8")).get("doctype") == "Report"
        }
        print_format_names = {
            json.loads(path.read_text(encoding="utf-8"))["name"]
            for path in (PACKAGE / "tp/print_format").rglob("*.json")
        }
        self.assertTrue({new for _old, new in assignments["REPORT_RENAMES"]}.issubset(report_names))
        self.assertTrue(
            {
                new
                for _old, new in assignments["PRINT_FORMAT_RENAMES"]
                if new != "Legacy Supplier Receipt Print Format"
            }.issubset(print_format_names)
        )

    def test_global_search_uses_frappe_entry_shape(self):
        entries = self.hooks.get("global_search_doctypes") or {}
        self.assertEqual(set(entries), {"Default"})
        for entry in entries["Default"]:
            self.assertIsInstance(entry, dict, "Frappe reads {'doctype': ...} entries")
            doctype = entry["doctype"]
            with self.subTest(doctype=doctype):
                self.assertTrue(doctype in self.doc_types, f"unknown DocType {doctype}")
                record = self.doc_types[doctype][1]
                self.assertFalse(record.get("istable"))
                self.assertTrue(
                    record.get("show_name_in_global_search")
                    or any(field.get("in_global_search") for field in record.get("fields") or []),
                    f"{doctype} exposes no global search fields",
                )


class TestTestHarness(unittest.TestCase):
    """Tests that touch the database must use Frappe's transactional base class."""

    def test_modules_use_frappe_test_case_classes(self):
        for path in (PACKAGE / "tests").glob("test_*.py"):
            if path.name == "test_conventions.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            with self.subTest(module=path.name):
                for node in ast.walk(tree):
                    if isinstance(node, ast.ClassDef):
                        for base in node.bases:
                            name = base.attr if isinstance(base, ast.Attribute) else getattr(base, "id", None)
                            self.assertNotIn(
                                name,
                                {"TestCase", "FrappeTestCase"},
                                f"{path.name}:{node.name} must extend frappe.tests.IntegrationTestCase",
                            )
                for node in tree.body:
                    if isinstance(node, ast.ImportFrom) and node.module == "frappe.tests.utils":
                        self.fail(f"{path.name} imports the deprecated frappe.tests.utils module")


class TestSourceHygiene(unittest.TestCase):
    def test_decorators_stay_attached_to_their_definition(self):
        # Python binds a decorator across blank lines, so a detached decorator
        # silently wraps the next definition instead of the intended one.
        for path in sorted((PACKAGE / "tests").glob("*.py")):
            lines = path.read_text(encoding="utf-8").splitlines()
            for index, line in enumerate(lines[:-1]):
                with self.subTest(path=path.name, line=index + 1):
                    if line.lstrip().startswith("@"):
                        self.assertTrue(
                            lines[index + 1].strip(),
                            "decorator is separated from its definition by a blank line",
                        )

    def test_text_sources_are_utf8_without_bom(self):
        suffixes = {".py", ".js", ".json", ".po", ".pot", ".md", ".txt", ".html", ".css"}
        for path in PACKAGE.rglob("*"):
            if path.suffix not in suffixes or not path.is_file():
                continue
            raw = path.read_bytes()
            with self.subTest(path=path.relative_to(APP_ROOT).as_posix()):
                self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "file starts with a UTF-8 BOM")
                raw.decode("utf-8")


def _source(relative: str) -> str:
    """Read a repository file named the way Frappe resolves it at runtime."""
    return (APP_ROOT / relative).read_text(encoding="utf-8")


def _record(relative: str) -> dict:
    return json.loads(_source(relative))


def _fields(record: dict) -> dict[str, dict]:
    return {field["fieldname"]: field for field in record.get("fields") or [] if field.get("fieldname")}


def _po_msgids(text: str) -> set[str]:
    """Collect msgids from PO text, joining multiline string continuations."""
    msgids: set[str] = set()
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        if not lines[index].startswith("msgid "):
            index += 1
            continue
        parts: list[str] = []
        while index < len(lines) and not lines[index].startswith("msgstr"):
            token = lines[index].removeprefix("msgid ").strip()
            if token:
                parts.append(ast.literal_eval(token))
            index += 1
        msgids.add("".join(parts))
    return msgids


class TestPackaging(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = tomllib.loads((APP_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        cls.app_version = next(
            node.value.value
            for node in ast.parse((PACKAGE / "__init__.py").read_text(encoding="utf-8")).body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets)
        )

    def test_declares_the_supported_frappe_versions(self):
        self.assertEqual(self.project["project"]["requires-python"], ">=3.14,<3.15")
        self.assertEqual(
            self.project["tool"]["bench"]["frappe-dependencies"],
            {
                "frappe": ">=16.65.0,<17.0.0",
                "erpnext": ">=16.63.0,<17.0.0",
                "hrms": ">=16.60.3,<17.0.0",
            },
        )

    def test_ci_uses_official_frappe_gettext_po_commands(self):
        workflow = (APP_ROOT / ".github/workflows/ci.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("bench generate-pot-file --app sotrama", workflow)
        self.assertIn("bench update-po-files --app sotrama --locale fr", workflow)
        self.assertIn("bench compile-po-to-mo --app sotrama --locale fr --force", workflow)
        self.assertIn('not has_translation(message) or "fuzzy" in message.flags', workflow)
        self.assertIn("def has_translation(message):", workflow)
        self.assertIn('Path("apps/sotrama/sotrama/locale/main.pot")', workflow)
        self.assertIn("Every active Gettext msgid must have a valid French translation", workflow)
        self.assertIn("Compiled French catalogue is missing active or valid translations", workflow)
        self.assertIn("babel.messages.mofile import read_mo", workflow)
        self.assertNotIn("compile-po-files", workflow)
        self.assertTrue((APP_ROOT / "sotrama/locale/fr.po").is_file())
        self.assertFalse((APP_ROOT / "sotrama/translations/fr.csv").exists())

    def test_ci_pins_the_latest_official_v16_app_tags(self):
        workflow = (APP_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertIn("--frappe-branch v16.65.0", workflow)
        self.assertIn("--branch v16.63.0 erpnext", workflow)
        self.assertIn("--branch v16.60.3 hrms", workflow)

    def test_builder_beta_print_format_strings_use_the_official_babel_extractor_hook(self):
        extractor_map = (APP_ROOT / "babel_extractors.csv").read_text(encoding="utf-8")
        self.assertIn(
            "**/print_format/*/*.json,sotrama.gettext.extractors.print_format.extract",
            extractor_map,
        )
        extractor = _source("sotrama/gettext/extractors/print_format.py")
        self.assertIn('fieldtype in ("Static Text", "StaticText")', extractor)
        self.assertIn('value.get("label")', extractor)
        self.assertIn('value.get("text")', extractor)

        try:
            from frappe.gettext.translate import get_method_map
        except ModuleNotFoundError as exc:
            if exc.name == "frappe":
                return
            raise
        self.assertIn(
            (
                "**/print_format/*/*.json",
                "sotrama.gettext.extractors.print_format.extract",
            ),
            get_method_map("sotrama"),
        )

    def test_builder_beta_extractor_matches_the_runtime_print_renderer(self):
        import io
        import json

        from sotrama.gettext.extractors.print_format import extract

        record = {
            "doctype": "Print Format",
            "name": "E.MNT.03 Test Format",
            "print_format_builder_beta": 1,
            "custom_format": 0,
            "format_data": json.dumps(
                {
                    "sections": [
                        {
                            "label": "Equipment Details",
                            "columns": [
                                {
                                    "fields": [
                                        {"fieldtype": "Data", "label": "Fleet Number"},
                                        {
                                            "fieldtype": "Static Text",
                                            "label": "Static Text Label",
                                            "text": chr(10).join(
                                                ["MAINTENANCE JOB CARD", "E.MNT.03", "  Fleet Operations  "]
                                            ),
                                        },
                                    ]
                                }
                            ],
                        }
                    ]
                }
            ),
        }
        extracted = list(extract(io.BytesIO(json.dumps(record).encode())))
        self.assertTrue(all(len(entry) == 4 for entry in extracted))
        # frappe.gettext extractors always name the gettext function; babel keeps
        # it in the second slot of a four-tuple.
        self.assertEqual({entry[1] for entry in extracted}, {"_"})
        messages = [message for _, _, message, _ in extracted]
        # A Static Text label never renders (StaticText.html has no label block),
        # and frappe._ strips the msgid before lookup, so lines are stripped too.
        self.assertEqual(
            messages,
            [
                "Equipment Details",
                "Fleet Number",
                "MAINTENANCE JOB CARD",
                "Fleet Operations",
            ],
        )

        try:
            from babel.messages.extract import extract as babel_extract
        except ModuleNotFoundError as exc:
            if exc.name != "babel":
                raise
        else:
            babel_messages = list(
                babel_extract(extract, io.BytesIO(json.dumps(record).encode()))
            )
            self.assertEqual([message for _, message, _, _ in babel_messages], messages)

    def test_builder_beta_static_text_keeps_word_headings_and_drops_only_codes(self):
        from sotrama.gettext.extractors.print_format import (
            is_translatable_static_text_line,
        )

        # StaticText.html passes every line to _(), so a one-word heading must
        # stay translatable even though it looks like a code.
        for line in (
            "NOTES",
            "TOTAL",
            "MAINTENANCE JOB CARD",
            "  Fleet Operations  ",
            "Signature:",
        ):
            self.assertTrue(is_translatable_static_text_line(line), line)
        for line in ("E.MNT.03", "A1", "VEH-001", "", "   ", "fa fa-truck", "120px"):
            self.assertFalse(is_translatable_static_text_line(line), line)

    def test_builder_beta_extractor_refuses_eval_labels_like_frappe(self):
        import io

        from sotrama.gettext.extractors.print_format import extract

        # frappe/gettext/extractors/utils.py: is_translatable() also rejects
        # strings starting with "eval:" — they are code expressions, not text.
        record = {
            "doctype": "Print Format",
            "name": "Expression Labels",
            "print_format_builder_beta": 1,
            "custom_format": 0,
            "format_data": json.dumps(
                {
                    "fields": [
                        {"fieldtype": "Data", "label": "eval:doc.status"},
                        {"fieldtype": "Data", "label": "eval: doc.status"},
                        {"fieldtype": "Data", "label": "Fleet Number"},
                    ]
                }
            ),
        }
        extracted = list(extract(io.BytesIO(json.dumps(record).encode())))
        self.assertEqual([entry[2] for entry in extracted], ["Fleet Number"])

    def test_builder_beta_extractor_resolves_each_string_to_its_own_source_line(self):
        import io

        from sotrama.gettext.extractors.print_format import extract

        # Prettified exports may carry the decoded layout, whose keys then have
        # their own physical lines. Every string must report the line of its own
        # key, the way frappe/gettext/extractors/doctype.py resolves each label.
        record = {
            "doctype": "Print Format",
            "name": "Line Numbers",
            "print_format_builder_beta": 1,
            "custom_format": 0,
            "format_data": {
                "sections": [
                    {
                        "label": "Equipment Details",
                        "columns": [
                            {
                                "fields": [
                                    {"fieldtype": "Data", "label": "Fleet Number"},
                                    {"fieldtype": "Data", "label": "Serial Number"},
                                ]
                            }
                        ],
                    }
                ]
            },
        }
        text = json.dumps(record, indent=2, ensure_ascii=False)
        extracted = list(extract(io.BytesIO(text.encode("utf-8"))))
        self.assertEqual(
            [entry[2] for entry in extracted],
            ["Equipment Details", "Fleet Number", "Serial Number"],
        )

        lines = text.splitlines()
        for lineno, _, message, _ in extracted:
            expected = next(
                index + 1
                for index, line in enumerate(lines)
                if f'"label": {json.dumps(message)}' in line
            )
            self.assertEqual(lineno, expected, message)
        self.assertEqual(len({entry[0] for entry in extracted}), 3)

        # The app's formats store the layout as a single JSON string, so every
        # string there resolves to the one physical line that holds it — the
        # lookup stays truthful instead of inventing inner offsets.
        relative = "sotrama/tp/print_format/fleet_vehicle_profile/fleet_vehicle_profile.json"
        real_text = _source(relative)
        format_data_line = next(
            index + 1
            for index, line in enumerate(real_text.splitlines())
            if '"format_data":' in line
        )
        real = list(extract(io.BytesIO(real_text.encode("utf-8"))))
        self.assertTrue(real)
        self.assertEqual({entry[0] for entry in real}, {format_data_line})

    def test_print_format_globs_cover_every_module_like_frappe(self):
        import tempfile
        from pathlib import Path

        lines = [
            line.strip()
            for line in (APP_ROOT / "babel_extractors.csv").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        # Frappe's own map never names a module: **/doctype/*/*.json,
        # **/report/*/*.json, **/workspace/*/*.json (frappe/babel_extractors.csv).
        self.assertEqual(
            lines, ["**/print_format/*/*.json,sotrama.gettext.extractors.print_format.extract"]
        )
        self.assertFalse(any(line.startswith("**/tp/") for line in lines))

        try:
            from babel.messages.extract import extract_from_dir
        except ModuleNotFoundError as exc:
            if exc.name != "babel":
                raise
            return

        record = {
            "doctype": "Print Format",
            "name": "Other Module",
            "print_format_builder_beta": 1,
            "custom_format": 0,
            "format_data": json.dumps(
                {"sections": [{"label": "Equipment Details"}]}
            ),
        }
        method_map = [tuple(line.split(",", 1)) for line in lines]
        with tempfile.TemporaryDirectory() as directory:
            # A print format outside the `tp` module must still be extracted.
            format_path = Path(
                directory, "sotrama", "transport", "print_format", "demo", "demo.json"
            )
            format_path.parent.mkdir(parents=True)
            format_path.write_text(json.dumps(record), encoding="utf-8")
            extracted = [
                message
                for _, _, message, _, _ in extract_from_dir(directory, method_map)
            ]
        self.assertEqual(extracted, ["Equipment Details"])

    def test_gettext_extractors_document_frappe_source_only_rule(self):
        readme = APP_ROOT / "sotrama/gettext/extractors/README.md"
        self.assertTrue(readme.is_file(), "extractors must document their constraints")
        text = readme.read_text(encoding="utf-8")
        # Same terms as frappe/gettext/extractors/README.md.
        self.assertIn("Extractors should run on source files only.", text)
        self.assertIn(
            "They should not depend on an active web server or database connection.", text
        )

    def test_french_catalog_project_id_matches_the_app_title(self):
        # frappe/gettext/translate.py new_catalog(): project=app_title, so a
        # regenerated catalogue writes the bare app title and must stay stable.
        app_title = next(
            node.value.value
            for node in ast.parse(_source("sotrama/hooks.py")).body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "app_title"
                for target in node.targets
            )
        )
        po_text = _source("sotrama/locale/fr.po")
        header = po_text.split('msgid ""\nmsgstr ""\n', 1)[1].split("\n\n", 1)[0]
        project_line = next(
            line for line in header.splitlines() if line.startswith('"Project-Id-Version:')
        )
        # Babel re-serializes the header as "Key:  value", so compare the value
        # itself: it must survive a regenerate/update cycle unchanged.
        project = project_line.strip('"').split(":", 1)[1].replace("\\n", "").strip()
        self.assertEqual(project, app_title)

    def test_every_app_print_format_string_reaches_the_pot_through_babel(self):
        import json
        import re

        try:
            from babel.messages.extract import DEFAULT_KEYWORDS, extract_from_dir
        except ModuleNotFoundError as exc:
            if exc.name != "babel":
                raise
            return

        method_map = [
            tuple(line.split(",", 1))
            for line in (APP_ROOT / "babel_extractors.csv")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        keywords = DEFAULT_KEYWORDS | {"_lt": None, "N_": None}
        extracted = {
            message
            for _, _, message, _, _ in extract_from_dir(
                str(APP_ROOT), method_map, keywords=keywords
            )
        }
        self.assertTrue(extracted, "the Builder Beta extractor produced no messages")

        # Mirrors frappe/templates/print_format/macros/: Data.html renders
        # _(df.label) and its subclasses inherit it; StaticText.html renders the
        # text lines; HTML.html renders the Jinja body; Barcode/Divider/
        # Spacer/FieldTemplate/Typst render no label at all; Table.html renders
        # column.label or column.fieldname and never the builder-only fields list.
        label_less = {"StaticText", "HTML", "Barcode", "Divider", "FieldTemplate", "Spacer", "Typst"}

        def visible_strings(layout):
            if isinstance(layout, dict):
                fieldtype = (layout.get("fieldtype") or "").replace(" ", "")
                if (
                    fieldtype not in label_less
                    and isinstance(layout.get("label"), str)
                    and layout["label"].strip()
                ):
                    yield "label", layout["label"]
                if fieldtype == "StaticText":
                    for line in (layout.get("text") or "").split("\n"):
                        if re.search(r"[a-zA-Z]", line):
                            yield "static", line
                elif fieldtype == "HTML":
                    for match in re.finditer(
                        r"""_[(]\s*(['\"]{1,3})((?:(?!\1).)*)\1\s*(?=[,)])""",
                        layout.get("html") or "",
                    ):
                        if re.search(r"[a-zA-Z]", match.group(2)):
                            yield "html", match.group(2)
                if fieldtype == "Table":
                    for column in layout.get("table_columns") or []:
                        if isinstance(column, dict) and not (column.get("label") or "").strip():
                            fieldname = (column.get("fieldname") or "").strip()
                            if re.search(r"[a-zA-Z]", fieldname):
                                yield "column", fieldname
                for key, child in layout.items():
                    if fieldtype == "Table" and key in {"fields", "merged_fields"}:
                        continue
                    if key not in {"label", "text", "html"}:
                        yield from visible_strings(child)
            elif isinstance(layout, list):
                for child in layout:
                    yield from visible_strings(child)

        missing = []
        for path in sorted((APP_ROOT / "sotrama").rglob("print_format/**/*.json")):
            record = json.loads(path.read_text(encoding="utf-8-sig"))
            if not record.get("format_data"):
                continue
            for kind, message in visible_strings(json.loads(record["format_data"])):
                if message in extracted:
                    continue
                stripped = message.strip()
                is_code = (
                    kind == "static"
                    and re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]*", stripped) is not None
                    and any(character.isdigit() for character in stripped)
                )
                if not is_code:
                    missing.append(f"{path.parent.name}: {message!r}")
        self.assertEqual(missing, [], "renderer strings missing from the POT")

    def test_report_column_labels_stay_extractable_and_translated(self):
        """A report builds `_(label)` from a table, so mark each label with N_.

        babel's python extractor only follows literal ``_(...)`` calls: a label
        that lives in the column table and reaches ``_()`` through the loop
        variable disappears from the POT, so ``update-po-files`` drops its
        French translation and the report falls back to English. ``N_`` is
        Frappe's extract-only marker (frappe.utils.translations.N_ returns the
        message unchanged), so it feeds the catalogue without changing what
        the renderer translates.
        """
        reports = (
            "sotrama/tp/report/equipment_register/equipment_register.py",
            "sotrama/tp/report/preventive_maintenance_summary/preventive_maintenance_summary.py",
            "sotrama/tp/report/equipment_history/equipment_history.py",
        )

        def column_labels(tree):
            for node in ast.walk(tree):
                if not isinstance(node, ast.ListComp) or not isinstance(
                    node.elt, ast.Dict
                ):
                    continue
                name = None
                for key, value in zip(node.elt.keys, node.elt.values, strict=True):
                    if (
                        isinstance(key, ast.Constant)
                        and key.value == "label"
                        and isinstance(value, ast.Call)
                        and isinstance(value.func, ast.Name)
                        and value.func.id == "_"
                        and value.args
                        and isinstance(value.args[0], ast.Name)
                    ):
                        name = value.args[0].id
                if name is None:
                    continue
                for generator in node.generators:
                    if not isinstance(generator.target, ast.Tuple):
                        continue
                    targets = [
                        element.id
                        for element in generator.target.elts
                        if isinstance(element, ast.Name)
                    ]
                    if name not in targets or not isinstance(
                        generator.iter, (ast.Tuple, ast.List)
                    ):
                        continue
                    index = targets.index(name)
                    for row in generator.iter.elts:
                        yield row.elts[index]

        po_entries = {}
        current_id = None
        current_str = ""
        field = None
        for line in _source("sotrama/locale/fr.po").splitlines():
            if line.startswith("msgctxt "):
                current_id, current_str, field = None, "", None
            elif line.startswith("msgid "):
                if current_id is not None:
                    po_entries[current_id] = current_str
                current_id = json.loads(line[6:])
                current_str, field = "", "id"
            elif line.startswith("msgstr "):
                current_str, field = json.loads(line[7:]), "str"
            elif line.startswith('"') and field == "id":
                current_id += json.loads(line)
            elif line.startswith('"') and field == "str":
                current_str += json.loads(line)
        if current_id is not None:
            po_entries[current_id] = current_str

        for relative in reports:
            labels = list(column_labels(ast.parse(_source(relative))))
            self.assertTrue(labels, f"no column table found in {relative}")
            for cell in labels:
                with self.subTest(report=relative, line=cell.lineno):
                    self.assertIsInstance(
                        cell,
                        ast.Call,
                        f"{relative}:{cell.lineno} label must be marked with N_()",
                    )
                    self.assertEqual(cell.func.id, "N_")
                    message = cell.args[0].value
                    self.assertTrue(
                        po_entries.get(message),
                        f"{relative}:{cell.lineno} {message!r} has no French entry",
                    )

    def test_doctype_fields_do_not_shadow_frappe_meta_methods(self):
        # Frappe v16.63.1 calls Meta.process() after loading the DocType.
        # A field named "process" shadows that bound method with its field value
        # (normally None), causing a TypeError during app installation/sync.
        for path in (APP_ROOT / "tp/doctype").rglob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("doctype") != "DocType":
                continue
            fields = _fields(record)
            self.assertNotIn("process", fields, str(path))

        register = _record(
            "sotrama/tp/doctype/controlled_document_register/controlled_document_register.json"
        )
        self.assertIn("process_name", _fields(register))
        status_field = next(field for field in register["fields"] if field.get("fieldname") == "status")
        self.assertEqual(status_field["options"], "Draft")
        self.assertEqual([permission["role"] for permission in register["permissions"]], ["System Manager"])
        fleet_workspace = _record("sotrama/tp/workspace/sotrama_fleet/sotrama_fleet.json")
        self.assertNotIn(
            "Controlled Document Register",
            {link.get("link_to") for link in fleet_workspace["links"]},
        )

    def test_maintenance_job_nature_options_are_unique(self):
        job_nature_options = [
            option
            for option in _fields(
                _record("sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.json")
            )["job_nature"]["options"].splitlines()
            if option
        ]
        self.assertEqual(len(job_nature_options), len(set(job_nature_options)))

    def test_script_reports_use_current_frappe_report_metadata(self):
        for path in (APP_ROOT / "sotrama/tp/report").rglob("*.json"):
            report = json.loads(path.read_text(encoding="utf-8"))
            if report.get("doctype") != "Report":
                continue
            with self.subTest(report=path):
                self.assertEqual(report.get("report_name"), report.get("name"))
                self.assertEqual(report.get("report_type"), "Script Report")
                self.assertEqual(report.get("module"), "TP")
                self.assertTrue(report.get("ref_doctype"))
                self.assertNotIn("query_report", report)
                self.assertNotIn("ref_report_type", report)

    def test_maintenance_print_cleanup_targets_post_rename_records(self):
        source = ast.parse(
            _source("sotrama/patches/v1_5/normalize_maintenance_print_formats.py")
        )
        assignments = {
            node.targets[0].id: ast.literal_eval(node.value)
            for node in source.body
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in {"REPORT_REPLACEMENTS", "PRINT_FORMAT_REPLACEMENTS"}
        }
        self.assertEqual(
            [row[1] for row in assignments["REPORT_REPLACEMENTS"]],
            ["Equipment Register", "Preventive Maintenance Summary", "Equipment History"],
        )
        self.assertEqual(
            [row[1] for row in assignments["PRINT_FORMAT_REPLACEMENTS"]],
            ["Maintenance Job Card", "Maintenance Job Card"],
        )

    def test_print_template_references_are_data_not_record_names_or_file_names(self):
        hooks_tree = ast.parse((PACKAGE / "hooks.py").read_text(encoding="utf-8"))
        doc_events_assignments = [
            node
            for node in hooks_tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "doc_events" for target in node.targets)
        ]
        self.assertEqual(len(doc_events_assignments), 1)
        hooks = _hooks()
        self.assertEqual(
            hooks["doc_events"]["Company"]["after_insert"],
            "sotrama.sotrama.document_control.on_company_after_insert",
        )

        template_doctype = _record(
            "sotrama/sotrama/doctype/sotrama_print_template/sotrama_print_template.json"
        )
        target_type = next(
            field for field in template_doctype["fields"] if field["fieldname"] == "target_type"
        )
        self.assertEqual(target_type["options"].splitlines(), ["Print Format", "Report"])

        settings_doctype = _record("sotrama/sotrama/doctype/sotrama_settings/sotrama_settings.json")
        settings_fields = {field["fieldname"]: field for field in settings_doctype["fields"]}
        for fieldname in ("tab_print_templates", "section_print_templates", "print_templates"):
            self.assertEqual(settings_fields[fieldname]["permlevel"], 1)
        self.assertTrue(
            any(
                permission.get("role") == "System Manager"
                and permission.get("permlevel") == 1
                and permission.get("read")
                and permission.get("write")
                for permission in settings_doctype["permissions"]
            )
        )

        defaults = json.loads(
            (PACKAGE / "sotrama/print_template_defaults.json").read_text(encoding="utf-8")
        )
        references = [row["document_reference"].casefold() for row in defaults if row.get("document_reference")]
        self.assertEqual(len(references), len(set(references)))

        print_formats = {}
        for path in (PACKAGE / "tp/print_format").rglob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(path.parent.name, _frappe_scrub(record["name"]))
            self.assertEqual(path.stem, _frappe_scrub(record["name"]))
            self.assertFalse(re.match(r"^E\.", record["name"]))
            print_formats[record["name"]] = (path, record)

        reports = {}
        for path in (PACKAGE / "tp/report").rglob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("doctype") != "Report":
                continue
            self.assertEqual(path.parent.name, _frappe_scrub(record["name"]))
            self.assertEqual(path.stem, _frappe_scrub(record["name"]))
            self.assertEqual(record["report_name"], record["name"])
            self.assertFalse(re.match(r"^E\.", record["name"]))
            reports[record["name"]] = (path, record)

        for row in defaults:
            if row.get("status") != "Active":
                continue
            if row["target_type"] == "Print Format":
                self.assertIn(row["target_name"], print_formats)
                path, record = print_formats[row["target_name"]]
                self.assertEqual(record["doc_type"], row["applies_to_doctype"])
                layout_text = record.get("format_data") or "{}"
                self.assertIn("sotrama_document_metadata", layout_text, str(path))
                self.assertIn(row["document_key"], layout_text, str(path))
                self.assertNotIn(row["document_reference"], layout_text, str(path))
            elif row["target_type"] == "Report":
                self.assertIn(row["target_name"], reports)
                path, record = reports[row["target_name"]]
                self.assertEqual(record["ref_doctype"], row["applies_to_doctype"])
                self.assertNotIn(row["document_reference"], record["name"])

        # E.MNG.11 belongs to the register Report, not the individual Risk Opportunity form.
        risk_template = next(row for row in defaults if row["document_key"] == "risk_opportunity_register")
        self.assertEqual(risk_template["document_reference"], "E.MNG.11")
        self.assertEqual(risk_template["target_name"], "Risk and Opportunity Register")
        self.assertNotIn("E.MNG.11", json.dumps(print_formats["Risk Opportunity Record"][1], ensure_ascii=False))

    def test_legacy_risk_record_print_formats_are_renamed_without_document_codes(self):
        source = _source("sotrama/patches/v1_5/rename_risk_opportunity.py")
        self.assertIn('("Print Format", "ISO Risk Register Entry", "Risk Opportunity Record")', source)
        self.assertIn('("Print Format", "Risk Register Entry", "Risk Opportunity Record")', source)
        self.assertIn('("Print Format", "E.MNG.11 Risk Opportunity Record", "Risk Opportunity Record")', source)
        record_format = _record(
            "sotrama/tp/print_format/risk_opportunity_record/risk_opportunity_record.json"
        )
        self.assertEqual(record_format["name"], "Risk Opportunity Record")
        self.assertNotIn("E.MNG.11", json.dumps(record_format, ensure_ascii=False))

    def test_package_version_is_a_release_version(self):
        self.assertRegex(self.app_version, r"^\d+\.\d+\.\d+$")

    def test_does_not_ship_a_package_json(self):
        # Bench runs a Yarn install whenever an app ships package.json.
        self.assertFalse((APP_ROOT / "package.json").exists())

    def test_every_patch_module_exists(self):
        for line in (PACKAGE / "patches.txt").read_text(encoding="utf-8").splitlines():
            patch = line.strip()
            if not patch or patch.startswith(("#", "[")):
                continue
            module = PACKAGE.joinpath(*patch.split(".")[1:]).with_suffix(".py")
            with self.subTest(patch=patch):
                self.assertTrue(module.is_file(), f"Patch module does not exist: {patch}")

    def test_every_patch_module_is_registered(self):
        """A patch that ships without a patches.txt entry can never run."""
        registered = {
            line.strip()
            for line in (PACKAGE / "patches.txt").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith(("#", "["))
        }
        for path in sorted((PACKAGE / "patches").rglob("*.py")):
            if path.name == "__init__.py":
                continue
            module = ".".join(path.relative_to(APP_ROOT).with_suffix("").parts)
            with self.subTest(patch=module):
                self.assertIn(
                    module,
                    registered,
                    f"Patch module ships without a patches.txt entry: {module}",
                )

    def test_ships_its_desk_assets(self):
        for relative in (
            "tests/js/test_fleet_form_permissions.js",
            "tests/js/test_report_filter_dependencies.js",
            "sotrama/public/js/operational_task.js",
            "sotrama/public/js/sotrama_settings.js",
            "sotrama/sotrama/doctype/sotrama_settings/sotrama_settings.json",
            "sotrama/sotrama/doctype/sotrama_print_template/sotrama_print_template.json",
            "sotrama/sotrama/print_template_defaults.json",
            "sotrama/docs/print-template-metadata.md",
        ):
            with self.subTest(path=relative):
                self.assertTrue((APP_ROOT / relative).is_file())

    def test_every_doctype_ships_its_controller_module(self):
        """Frappe imports the module of every DocType it syncs.

        ``DocType.on_update`` calls ``on_doctype_update`` through
        ``load_doctype_module``, so a DocType JSON without its controller raises
        ImportError while the app installs: ``bench install-app sotrama`` fails
        before a single test runs.
        """
        for path in PACKAGE.rglob("doctype/*/*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("doctype") != "DocType":
                continue
            with self.subTest(doctype=record["name"]):
                self.assertTrue(
                    path.with_suffix(".py").is_file(),
                    f"{record['name']} ships no controller module",
                )

    def test_every_record_json_declares_its_name(self):
        for path in PACKAGE.rglob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "doctype" in data:
                with self.subTest(path=path.relative_to(APP_ROOT).as_posix()):
                    self.assertTrue(data.get("name"), "Frappe record JSON is missing its name")

    def test_removed_upstream_apis_are_not_referenced(self):
        removed = (
            "Daily Work Summary",
            "Daily Work Summary Group",
            "Identification Document Type",
            "hierarchy_chart",
        )
        for path in PACKAGE.rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".js", ".json", ".md"}:
                continue
            if PACKAGE / "tests" in path.parents:
                continue
            source = path.read_text(encoding="utf-8")
            for api in removed:
                with self.subTest(path=path.relative_to(APP_ROOT).as_posix(), api=api):
                    self.assertNotIn(api, source, f"Removed HRMS API {api} is still referenced")


class TestSettingsAndDesignations(unittest.TestCase):
    def test_settings_do_not_offer_the_removed_designation_import(self):
        settings = _record("sotrama/sotrama/doctype/sotrama_settings/sotrama_settings.json")
        self.assertNotIn("add_public_works_designations", _fields(settings))

    def test_curated_job_titles_are_unique_and_trimmed(self):
        tree = ast.parse(_source("sotrama/designations.py"))
        assignment = next(
            node
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "PUBLIC_WORKS_DESIGNATIONS"
                for target in node.targets
            )
        )
        names = list(ast.literal_eval(assignment.value))
        self.assertEqual(len(names), 202, "Expected the curated BTPH job title list")
        self.assertTrue(all(name and name == name.strip() for name in names))


class TestFleetDocTypeRules(unittest.TestCase):
    def test_operational_fleet_doctypes_have_safe_search_fields(self):
        expected = {
            "breakdown_incident": ["vehicle", "location", "severity", "status"],
            "fleet_maintenance_plan": ["vehicle", "job_type", "schedule_type", "status"],
            "maintenance_job_card": ["vehicle", "job_nature", "job_type", "status"],
            "operational_task": ["vehicle", "task_type", "project", "status"],
            "vehicle_inspection": ["vehicle", "inspection_type", "overall_status"],
        }
        for folder, search_fields in expected.items():
            record = _record(f"sotrama/tp/doctype/{folder}/{folder}.json")
            fields = _fields(record)
            self.assertEqual(record.get("search_fields", "").split(", "), search_fields)
            for fieldname in search_fields:
                with self.subTest(doctype=record["name"], field=fieldname):
                    self.assertIn(fieldname, fields)
                    self.assertFalse(fields[fieldname].get("hidden"))
                    self.assertEqual(fields[fieldname].get("permlevel", 0), 0)

    def test_fleet_reports_default_to_the_users_company(self):
        reports = (
            "equipment_history",
            "equipment_register",
            "fleet_cost_analysis",
            "preventive_maintenance_summary",
            "upcoming_document_expiries",
            "risk_and_opportunity_register",
        )
        for report in reports:
            source = _source(f"sotrama/tp/report/{report}/{report}.js")
            with self.subTest(report=report):
                self.assertIn('default: frappe.defaults.get_user_default("Company")', source)
                expected_query = (
                    "sotrama.tp.report.risk_and_opportunity_register.risk_and_opportunity_register.search_risk_opportunity_companies"
                    if report == "risk_and_opportunity_register"
                    else "sotrama.tp.settings.search_fleet_report_companies"
                )
                self.assertIn(f'query: "{expected_query}"', source)

    def test_submitted_vehicle_and_driver_link_changes_keep_server_validation(self):
        vehicle_source = _source("sotrama/tp/doctype/fleet_vehicle/fleet_vehicle.py")
        self.assertIn("def before_update_after_submit(self):", vehicle_source)
        self.assertIn("self._validate_primary_driver_link()", vehicle_source)

        driver_source = _source("sotrama/tp/doctype/fleet_driver/fleet_driver.py")
        self.assertIn("def before_update_after_submit(self):", driver_source)
        self.assertIn("self._validate_employee_link()", driver_source)

    def test_return_to_service_audit_fields_are_not_mutable_after_submit(self):
        fields = _fields(
            _record("sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.json")
        )
        for fieldname in (
            "technician_signoff_by",
            "technician_signoff_at",
            "return_to_service_status",
            "return_to_service_approved_by",
            "return_to_service_approved_at",
        ):
            with self.subTest(field=fieldname):
                self.assertTrue(fields[fieldname]["read_only"])
                self.assertFalse(fields[fieldname].get("allow_on_submit", False))

    def test_controlled_document_register_preserves_unapproved_state_by_default(self):
        record = _record(
            "sotrama/tp/doctype/controlled_document_register/controlled_document_register.json"
        )
        fields = _fields(record)
        self.assertEqual(fields["status"]["default"], "Draft")
        self.assertEqual(fields["status"]["options"], "Draft")
        for fieldname in ("document_reference", "title", "revision", "source_file", "owner"):
            with self.subTest(field=fieldname):
                self.assertIn(fieldname, fields)
        self.assertEqual(fields["company"]["options"], "Company")
        self.assertEqual(fields["company"]["reqd"], 1)
        for fieldname in ("approved_by", "approved_on"):
            with self.subTest(field=fieldname):
                self.assertTrue(fields[fieldname]["read_only"])
        self.assertTrue(any(row["role"] == "System Manager" and row.get("write") for row in record["permissions"]))
        self.assertFalse(any(row.get("share") for row in record["permissions"]))
        self.assertEqual({row["role"] for row in record["permissions"]}, {"System Manager"})

    def test_quality_registers_are_not_reimplemented_as_sotrama_doctypes(self):
        names = set(_doc_types())
        self.assertNotIn("Quality Goal", names)
        self.assertNotIn("Quality Review", names)
        self.assertNotIn("Quality Action", names)

    def test_controlled_document_register_owner_cannot_self_approve_by_metadata(self):
        source = _source(
            "sotrama/tp/doctype/controlled_document_register/controlled_document_register.py"
        )
        self.assertIn("def validate(self)", source)
        self.assertIn("status cannot be changed directly", source.lower())
        self.assertIn("authorized approval workflow first", source)
        self.assertIn("immutable after approval", source)

    def test_controlled_document_register_is_company_scoped_and_non_shareable(self):
        record = _record(
            "sotrama/tp/doctype/controlled_document_register/controlled_document_register.json"
        )
        permissions = record["permissions"]
        self.assertTrue(all(not row.get("share") for row in permissions))
        self.assertTrue(all(not row.get("delete") for row in permissions))
        self.assertTrue(all(not row.get("export") for row in permissions))
        self.assertEqual(
            _fields(record)["company"].get("reqd"), 1
        )
        source = _source("sotrama/tp/doctype/controlled_document_register/controlled_document_register.py")
        self.assertIn("validate_company_access(self.company", source)
        self.assertIn('"Controlled Document Register": "sotrama.permissions.enforce_fleet_company_user_permissions"', _source("sotrama/hooks.py"))
        self.assertIn(
            "Controlled Document Register",
            _source("sotrama/permissions.py"),
        )

    def test_controlled_document_register_controller_enforces_company_access(self):
        source = _source("sotrama/tp/doctype/controlled_document_register/controlled_document_register.py")
        self.assertIn("validate_company_access(self.company", source)

    def test_maintenance_fields_cover_the_source_intervention_and_schedule_data(self):
        job_fields = _fields(
            _record("sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.json")
        )
        for fieldname in (
            "job_date",
            "vehicle",
            "job_nature",
            "labour_lines",
            "reported_issue",
            "diagnosis",
            "work_performed",
            "work_start_time",
            "work_end_time",
            "functional_test_result",
            "functional_test_notes",
            "parts_used",
            "other_costs",
            "supplier",
            "technician_signoff_by",
        ):
            with self.subTest(field=fieldname):
                self.assertIn(fieldname, job_fields)

        plan_fields = _fields(
            _record("sotrama/tp/doctype/fleet_maintenance_plan/fleet_maintenance_plan.json")
        )
        self.assertIn("Operating Hours", plan_fields["schedule_type"]["options"])
        self.assertIn("interval_hours", plan_fields)

    def test_maintenance_source_reports_use_standard_metadata_and_permission_scoped_sources(self):
        reports = {
            "Equipment Register": ("equipment_register", "Fleet Vehicle"),
            "Preventive Maintenance Summary": ("preventive_maintenance_summary", "Fleet Maintenance Plan"),
            "Equipment History": ("equipment_history", "Fleet Vehicle"),
            "Risk and Opportunity Register": ("risk_and_opportunity_register", "Risk Opportunity"),
        }
        for report_name, (folder, ref_doctype) in reports.items():
            with self.subTest(report=report_name):
                metadata = _record(f"sotrama/tp/report/{folder}/{folder}.json")
                source = _source(f"sotrama/tp/report/{folder}/{folder}.py")
                self.assertEqual(metadata["name"], report_name)
                self.assertEqual(metadata["report_name"], report_name)
                self.assertEqual(metadata["report_type"], "Script Report")
                self.assertEqual(metadata["ref_doctype"], ref_doctype)
                self.assertEqual(metadata["is_standard"], "Yes")
                self.assertEqual(metadata["module"], "TP")
                self.assertNotIn("query_report", metadata)
                self.assertIn("frappe.get_list(", source)
                self.assertNotIn("frappe.get_all(\"Fleet Vehicle\"", source)
                self.assertIn("def execute(filters=None)", source)
        source = _source("sotrama/tp/report/equipment_history/equipment_history.py")
        self.assertIn('"docstatus", "=", 1', source)
        self.assertIn('"parentfield": "labour_lines"', source)
        self.assertIn('"parentfield": "parts_used"', source)
        self.assertIn('"job_nature"', source)
        preventive_source = _source(
            "sotrama/tp/report/preventive_maintenance_summary/preventive_maintenance_summary.py"
        )
        self.assertIn('"interval_months"', preventive_source)
        self.assertIn('"interval_km"', preventive_source)
        self.assertIn('"interval_hours"', preventive_source)
        self.assertIn('"Maintenance Job Type"', preventive_source)
        self.assertNotIn("get_meter_reading_at(", preventive_source)
        logistics_source = _source(
            "sotrama/tp/doctype/fleet_logistics_plan/fleet_logistics_plan.py"
        )
        self.assertIn(".for_update()", logistics_source)
        self.assertIn("(plan.company == self.company)", logistics_source)

    def test_meter_reading_sources_and_maintenance_history_are_not_parallelized(self):
        reading_fields = _fields(
            _record("sotrama/tp/doctype/vehicle_meter_reading/vehicle_meter_reading.json")
        )
        self.assertEqual(reading_fields["vehicle"]["options"], "Fleet Vehicle")
        self.assertIn("source_type", reading_fields)
        self.assertIn("source_document", reading_fields)
        self.assertIn("correction_of", reading_fields)
        self.assertIn("superseded_by", reading_fields)

        report_dirs = {
            path.parent.name for path in (PACKAGE / "tp/report").glob("*/*.json")
        }
        self.assertIn("equipment_history", report_dirs)
        self.assertNotIn("e_mnt_04_equipment_history", report_dirs)

    def test_job_card_child_rows_document_the_official_sources(self):
        fields = _fields(_record("sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.json"))
        self.assertIn("ERPNext Item", fields["parts_used"]["description"])
        self.assertIn("Frappe HR Employee", fields["labour_lines"]["description"])

    def test_job_card_cost_fields_use_the_company_currency(self):
        fields = _fields(_record("sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.json"))
        self.assertEqual(fields["currency"]["fetch_from"], "company.default_currency")
        for fieldname in (
            "estimated_parts_cost",
            "total_parts_cost",
            "total_labour_cost",
            "total_other_cost",
            "estimated_total_cost",
            "total_cost",
        ):
            with self.subTest(field=fieldname):
                self.assertEqual(fields[fieldname]["options"], "currency")

    def test_job_card_links_to_a_breakdown_are_server_managed(self):
        fields = _fields(_record("sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.json"))
        self.assertTrue(fields["linked_breakdown"]["hidden"])
        self.assertTrue(fields["linked_breakdown"]["read_only"])
        self.assertTrue(fields["linked_breakdown_incident"]["read_only"])

    def test_child_tables_expose_their_grid_columns(self):
        grid_columns = {
            "inspection_item": ("category", "item_details", "status"),
            "job_card_part": ("item", "quantity", "rate", "amount"),
            "job_card_labour": ("mechanic", "mechanic_name", "hours", "rate", "amount"),
            "job_card_other_cost": ("description", "category", "amount", "date"),
            "breakdown_photo": ("photo", "caption", "photo_date"),
            "job_card_photo": ("photo", "caption", "photo_date"),
            "vehicle_document": ("document_type", "issue_date", "expiry_date", "attachment"),
        }
        for doctype, fieldnames in grid_columns.items():
            fields = _fields(_record(f"sotrama/tp/doctype/{doctype}/{doctype}.json"))
            for fieldname in fieldnames:
                with self.subTest(doctype=doctype, field=fieldname):
                    self.assertTrue(
                        fields[fieldname].get("in_list_view"),
                        f"{doctype}.{fieldname} is hidden in its parent grid",
                    )

    def test_labour_rows_label_the_hr_employee_as_the_mechanic(self):
        fields = _fields(_record("sotrama/tp/doctype/job_card_labour/job_card_labour.json"))
        self.assertEqual(fields["mechanic"]["label"], "Employee (Mechanic)")
        self.assertTrue(fields["mechanic"]["in_list_view"])
        self.assertTrue(fields["mechanic_name"]["in_list_view"])

    def test_inspection_status_defaults_and_column_rules(self):
        item_fields = _fields(_record("sotrama/tp/doctype/inspection_item/inspection_item.json"))
        self.assertEqual(item_fields["status"]["default"], "Not Checked")
        self.assertIn("Not Checked", item_fields["status"]["options"])
        self.assertEqual(item_fields["is_safety_critical"]["permlevel"], 1)
        inspection = _record("sotrama/tp/doctype/vehicle_inspection/vehicle_inspection.json")
        self.assertTrue(_fields(inspection)["overall_status"]["read_only"])
        for role in ("Fleet Manager", "System Manager"):
            with self.subTest(role=role):
                self.assertTrue(
                    any(
                        row["role"] == role
                        and row.get("permlevel") == 1
                        and row.get("read")
                        and row.get("write")
                        for row in inspection["permissions"]
                    ),
                    f"{role} must control the safety-critical columns",
                )

    def test_driver_field_permission_levels(self):
        fields = _fields(_record("sotrama/tp/doctype/fleet_driver/fleet_driver.json"))
        self.assertEqual(fields["employee"]["permlevel"], 3)
        self.assertFalse(fields["employee"].get("in_list_view"))
        self.assertIn("Only HR Manager and System Manager", fields["employee"]["description"])
        for fieldname in ("phone", "email", "license_class", "license_expiry", "total_incidents", "notes"):
            with self.subTest(field=fieldname):
                self.assertEqual(fields[fieldname]["permlevel"], 2)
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
            with self.subTest(field=fieldname):
                self.assertEqual(fields[fieldname]["permlevel"], 1)
        self.assertIn("personal number", fields["phone"].get("description", ""))
        self.assertIn("personal email", fields["email"].get("description", ""))

    def test_driver_role_scope(self):
        permissions = _record("sotrama/tp/doctype/fleet_driver/fleet_driver.json")["permissions"]
        self.assertFalse(
            any(row["role"] == "Fleet Manager" and row.get("permlevel") == 1 for row in permissions)
        )
        self.assertTrue(
            any(
                row["role"] == "Fleet Manager"
                and row.get("permlevel") == 2
                and row.get("read")
                and row.get("write")
                for row in permissions
            )
        )
        self.assertFalse(
            any(row["role"] == "Fleet Manager" and row.get("permlevel") == 3 for row in permissions)
        )
        self.assertFalse(any(row["role"] == "Workshop" and row.get("permlevel", 0) > 0 for row in permissions))
        for role in ("HR Manager", "System Manager"):
            for permlevel in (1, 2, 3):
                with self.subTest(role=role, permlevel=permlevel):
                    self.assertTrue(
                        any(
                            row["role"] == role
                            and row.get("permlevel") == permlevel
                            and row.get("read")
                            and row.get("write")
                            for row in permissions
                        )
                    )

    def test_vehicle_valuation_fields_are_restricted(self):
        fields = _fields(_record("sotrama/tp/doctype/fleet_vehicle/fleet_vehicle.json"))
        self.assertEqual(fields["currency"]["fetch_from"], "company.default_currency")
        for fieldname in ("acquisition_value", "current_value", "salvage_value", "insurance_value"):
            with self.subTest(field=fieldname):
                self.assertEqual(fields[fieldname]["options"], "currency")
        for fieldname in (
            "acquisition_date",
            "acquisition_value",
            "current_value",
            "depreciation_rate",
            "salvage_value",
            "insurance_value",
            "asset",
        ):
            with self.subTest(field=fieldname):
                self.assertEqual(fields[fieldname]["permlevel"], 1)

    def test_company_defaults_are_restricted_to_system_managers(self):
        settings = _record("sotrama/tp/doctype/tp_settings/tp_settings.json")
        fields = _fields(settings)
        self.assertEqual(fields["block_expired_driver_license"]["default"], "0")
        for fieldname in ("tab_company_defaults", "tab_company_matrix"):
            with self.subTest(tab=fieldname):
                self.assertEqual(fields[fieldname]["fieldtype"], "Tab Break")
                self.assertEqual(fields[fieldname]["permlevel"], 2)
        for fieldname in (
            "default_company",
            "default_company_classification",
            "default_department",
            "default_cost_center",
            "default_parts_warehouse",
            "company_defaults",
        ):
            with self.subTest(field=fieldname):
                self.assertEqual(fields[fieldname]["permlevel"], 2)
        self.assertTrue(
            any(
                row["role"] == "System Manager"
                and row.get("permlevel") == 2
                and row.get("read")
                and row.get("write")
                for row in settings["permissions"]
            )
        )
        for role in ("Fleet Manager", "HR Manager", "Workshop"):
            with self.subTest(role=role):
                self.assertFalse(
                    any(row["role"] == role and row.get("permlevel") == 2 for row in settings["permissions"])
                )

    def test_operational_task_allocation_fields(self):
        fields = _fields(_record("sotrama/tp/doctype/operational_task/operational_task.json"))
        self.assertEqual(fields["logistics_plan_allocation"]["fieldtype"], "Data")
        self.assertEqual(fields["logistics_allocation_title"]["read_only"], 1)

    def test_logistics_allocations_keep_distinct_people_and_variable_capacity(self):
        allocation = _fields(
            _record(
                "sotrama/tp/doctype/fleet_logistics_plan_allocation/fleet_logistics_plan_allocation.json"
            )
        )
        self.assertEqual(allocation["chauffeur"]["options"], "Fleet Driver")
        self.assertEqual(allocation["equipment_operator"]["options"], "Fleet Driver")

        plan = _record(
            "sotrama/tp/doctype/fleet_logistics_plan/fleet_logistics_plan.json"
        )
        plan_fields = _fields(plan)
        self.assertEqual(plan_fields["allocations"]["fieldtype"], "Table")
        self.assertEqual(plan_fields["allocations"]["options"], "Fleet Logistics Plan Allocation")
        self.assertNotIn("max_allocations", plan_fields)

        task = _fields(_record("sotrama/tp/doctype/operational_task/operational_task.json"))
        self.assertIn("mission_order_reference", task)
        self.assertEqual(task["mission_order_reference"]["fieldtype"], "Data")

    def test_operational_task_transport_evidence_fields(self):
        fields = _fields(_record("sotrama/tp/doctype/operational_task/operational_task.json"))
        for fieldname in (
            "transport_basis",
            "transport_regulatory_status",
            "transport_authority_reference",
            "transport_authority_decision_date",
            "transport_authority_evidence",
        ):
            with self.subTest(field=fieldname):
                self.assertIn(fieldname, fields, "Transport evidence is part of the regulatory workflow")

    def test_workshop_role_follows_least_privilege(self):
        read_only = (
            "fleet_vehicle",
            "fleet_driver",
            "operational_task",
            "fleet_maintenance_plan",
            "fleet_logistics_plan",
            "maintenance_job_type",
            "vehicle_make",
            "vehicle_model",
        )
        for doctype in read_only:
            permissions = _record(f"sotrama/tp/doctype/{doctype}/{doctype}.json")["permissions"]
            workshop = next(
                row for row in permissions if row["role"] == "Workshop" and row.get("permlevel", 0) == 0
            )
            with self.subTest(doctype=doctype):
                self.assertTrue(workshop.get("read"))
                for action in ("write", "create", "delete", "submit", "cancel", "amend"):
                    self.assertFalse(workshop.get(action, 0), f"Workshop unexpectedly has {action}")
        for doctype in ("maintenance_job_card", "vehicle_inspection", "breakdown_incident"):
            permissions = _record(f"sotrama/tp/doctype/{doctype}/{doctype}.json")["permissions"]
            workshop = next(
                row for row in permissions if row["role"] == "Workshop" and row.get("permlevel", 0) == 0
            )
            with self.subTest(doctype=doctype):
                self.assertTrue(workshop.get("write"))
                self.assertTrue(workshop.get("create"))
                self.assertTrue(workshop.get("submit"))
                self.assertFalse(workshop.get("cancel", 0))

    def test_only_system_managers_may_share_fleet_records(self):
        for doctype in (
            "fleet_vehicle",
            "fleet_driver",
            "vehicle_inspection",
            "breakdown_incident",
            "operational_task",
            "fleet_maintenance_plan",
            "maintenance_job_card",
            "company_classification",
        ):
            permissions = _record(f"sotrama/tp/doctype/{doctype}/{doctype}.json")["permissions"]
            with self.subTest(doctype=doctype):
                self.assertTrue(
                    any(
                        row["role"] == "System Manager"
                        and row.get("permlevel", 0) == 0
                        and row.get("share") == 1
                        for row in permissions
                    )
                )
                self.assertTrue(
                    all(row["role"] == "System Manager" for row in permissions if row.get("share"))
                )
                for role in ("Fleet Manager", "Workshop", "HRMS Employee"):
                    self.assertFalse(any(row["role"] == role and row.get("share") for row in permissions))
        settings = _record("sotrama/tp/doctype/tp_settings/tp_settings.json")["permissions"]
        self.assertFalse(any(row.get("share") for row in settings))

    def test_company_is_required_on_every_company_scoped_doctype(self):
        for doctype in (
            "fleet_vehicle",
            "fleet_driver",
            "operational_task",
            "maintenance_job_card",
            "vehicle_inspection",
            "breakdown_incident",
            "fleet_maintenance_plan",
            "fleet_logistics_plan",
            "company_classification",
        ):
            fields = _fields(_record(f"sotrama/tp/doctype/{doctype}/{doctype}.json"))
            with self.subTest(doctype=doctype):
                self.assertEqual(
                    fields["company"].get("reqd"), 1, "Company scoping drives queries and permissions"
                )

    def test_print_formats_use_the_builder_beta_layout(self):
        for path in sorted((PACKAGE / "tp/print_format").glob("*/*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            with self.subTest(print_format=path.stem):
                self.assertEqual(record["print_format_builder_beta"], 1)
                self.assertEqual(record.get("print_format_builder"), 0)
                self.assertEqual(record.get("custom_format"), 0)
                self.assertFalse(record.get("disabled"), "Print formats must stay available in the print dialog")
                self.assertEqual(record.get("standard"), "Yes")
                layout = json.loads(record["format_data"])
                self.assertIsInstance(layout, dict)
                self.assertIsInstance(layout.get("sections"), list)

    def test_operational_task_record_prints_internal_material_request_details(self):
        doctype = _record("sotrama/tp/doctype/operational_task/operational_task.json")
        fields = {field.get("fieldname"): field for field in doctype["fields"]}
        self.assertEqual(fields["material_request"]["fieldtype"], "Link")
        self.assertEqual(fields["material_request"]["options"], "Material Request")
        self.assertEqual(fields["requester_name"]["fieldtype"], "Data")
        self.assertEqual(fields["requester_function"]["fieldtype"], "Data")
        self.assertEqual(
            fields["requester_name"]["mandatory_depends_on"],
            "eval:doc.status == 'Completed'",
        )
        self.assertEqual(
            fields["requester_function"]["mandatory_depends_on"],
            "eval:doc.status == 'Completed'",
        )

        record = _record(
            "sotrama/tp/print_format/operational_task_record/operational_task_record.json"
        )
        self.assertEqual(record["print_format_builder_beta"], 1)
        self.assertEqual(record.get("print_format_builder"), 0)
        self.assertEqual(record.get("custom_format"), 0)
        layout = json.loads(record["format_data"])
        section = next(
            section for section in layout["sections"] if section["label"] == "Request Details"
        )
        printed_fields = [
            field for column in section["columns"] for field in column["fields"]
        ]
        by_name = {field["fieldname"]: field for field in printed_fields}
        self.assertTrue(
            {"material_request", "requester_name", "requester_function", "requester_signature"}
            .issubset(by_name)
        )
        self.assertEqual(by_name["requester_signature"]["fieldtype"], "HTML")
        self.assertIn("Requester Signature", by_name["requester_signature"]["html"])

    def test_job_card_print_format_lists_parts_and_labour(self):
        record = _record(
            "sotrama/tp/print_format/maintenance_job_card/maintenance_job_card.json"
        )
        self.assertEqual(record["print_format_builder_beta"], 1)
        sections = {section["label"] for section in json.loads(record["format_data"])["sections"]}
        self.assertIn("Spare Parts and Materials", sections)
        self.assertIn("Technicians and Labour", sections)

    def test_all_maintenance_source_print_formats_use_editor_beta_and_english_default(self):
        for path in sorted((PACKAGE / "tp/print_format").glob("*/*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            layout = json.loads(record["format_data"])
            with self.subTest(print_format=path.stem):
                self.assertEqual(record["print_format_builder_beta"], 1)
                self.assertEqual(record.get("draft_data", ""), "")
                self.assertNotIn("default_print_language", record)
                self.assertTrue(layout.get("sections"))

    def test_e_mnt_03_uses_native_builder_fields_and_no_embedded_html(self):
        record = _record(
            "sotrama/tp/print_format/maintenance_job_card/maintenance_job_card.json"
        )
        self.assertNotIn("default_print_language", record)
        layout = json.loads(record["format_data"])
        fields = [
            field
            for section in layout["sections"]
            for column in section["columns"]
            for field in column["fields"]
        ]
        self.assertTrue(
            {"job_nature", "functional_test_result", "other_costs", "technician_signoff_by"}
            .issubset({field.get("fieldname") for field in fields})
        )
        self.assertFalse(any(field.get("fieldtype") in {"HTML", "Custom HTML"} for field in fields))
        header_fields = [field for column in layout["header"]["columns"] for field in column["fields"]]
        metadata = next(field for field in header_fields if field.get("fieldname") == "document_metadata")
        self.assertEqual(metadata.get("fieldtype"), "HTML")
        self.assertIn("sotrama_document_metadata", metadata.get("html", ""))
        self.assertNotIn("E.MNT.03", json.dumps(layout, ensure_ascii=False))

    def test_e_log_03_to_05_and_e_mnt_03_formats_use_dynamic_metadata_and_source_fields(self):
        expected = {
            "stock_transfer_voucher": ("Stock Entry", {"idx", "item_code", "item_name", "qty"}, "stock_transfer_voucher"),
            "goods_receipt_voucher": ("Stock Entry", {"idx", "item_name", "qty"}, "goods_receipt_voucher"),
            "material_issue_voucher": ("Stock Entry", {"item_code", "item_name", "qty"}, "material_issue_voucher"),
        }
        for directory, (doctype, required_rows, template_key) in expected.items():
            record = _record(f"sotrama/tp/print_format/{directory}/{directory}.json")
            layout = json.loads(record["format_data"])
            table_fields = {
                column.get("fieldname")
                for section in layout["sections"]
                for container in section["columns"]
                for field in container["fields"]
                if field.get("fieldtype") == "Table"
                for column in field.get("fields", field.get("table_columns", []))
            }
            footer_fields = [field for column in layout["footer"]["columns"] for field in column["fields"]]
            metadata = next(field for field in footer_fields if field.get("fieldname") == "document_metadata")
            with self.subTest(format=directory):
                self.assertEqual(record["doc_type"], doctype)
                self.assertEqual(layout["page"]["size"], "A4")
                self.assertEqual(layout["page"]["orientation"], "Portrait")
                self.assertTrue(required_rows.issubset(table_fields))
                self.assertIn("sotrama_document_metadata", metadata.get("html", ""))
                self.assertIn(template_key, metadata.get("html", ""))
                self.assertNotIn("E.LOG.", json.dumps(layout, ensure_ascii=False))
                self.assertNotIn("?", json.dumps(layout, ensure_ascii=False))

        goods_receipt = _record("sotrama/tp/print_format/goods_receipt_voucher/goods_receipt_voucher.json")
        self.assertEqual(goods_receipt["doc_type"], "Stock Entry")
        goods_layout = json.loads(goods_receipt["format_data"])
        goods_table = next(
            field
            for section in goods_layout["sections"]
            for column in section["columns"]
            for field in column["fields"]
            if field.get("fieldname") == "items"
        )
        self.assertEqual(goods_table["options"], "Stock Entry Detail")
        self.assertEqual(
            {field["fieldname"] for field in goods_table["fields"]},
            {"idx", "item_name", "qty"},
        )
        self.assertIn("sotrama_depositor_function", json.dumps(goods_layout))
        self.assertIn("sotrama_depositor_name", json.dumps(goods_layout))
        stock_entry_source = _source("sotrama/setup/stock_entry.py")
        self.assertNotIn("custom_fields", _hooks())
        for fieldname in (
            "sotrama_document_details_section",
            "sotrama_depositor_name",
            "sotrama_depositor_function",
            "sotrama_recipient_name",
            "sotrama_recipient_function",
        ):
            self.assertIn(fieldname, stock_entry_source)
        self.assertIn("create_custom_fields({\"Stock Entry\": missing}, update=False)", stock_entry_source)
        self.assertIn("Managed by Sotrama", stock_entry_source)
        self.assertIn("eval:doc.purpose == 'Material Receipt'", stock_entry_source)
        install_source = _source("sotrama/setup/install.py")
        self.assertIn("ensure_stock_entry_document_fields()", install_source)
        self.assertIn("ensure_quality_procedure_profile_fields()", install_source)

        quality_source = _source("sotrama/setup/quality.py")
        for fieldname in (
            "sotrama_company",
            "sotrama_process_purpose",
            "sotrama_process_scope",
            "sotrama_process_interfaces",
            "sotrama_process_downstream_interfaces",
            "sotrama_process_resources",
            "sotrama_process_inputs",
            "sotrama_process_outputs",
            "sotrama_process_documented_information",
            "sotrama_process_references",
            "sotrama_responsible_function",
            "sotrama_related_documents",
        ):
            self.assertIn(fieldname, quality_source)
        self.assertIn('"Quality Procedure Process"', quality_source)
        self.assertIn('"Quality Goal Objective"', quality_source)
        self.assertIn('"Quality Review Objective"', quality_source)
        self.assertIn("create_custom_fields({doctype: missing}, update=False)", quality_source)
        stock_entry_source = _source("sotrama/setup/stock_entry.py")
        self.assertIn("sotrama_storekeeper_name", stock_entry_source)
        self.assertIn("sotrama_storekeeper_function", stock_entry_source)
        issue_layout = json.loads(_record("sotrama/tp/print_format/material_issue_voucher/material_issue_voucher.json")["format_data"])
        self.assertIn("sotrama_recipient_name", json.dumps(issue_layout))
        self.assertIn("sotrama_recipient_function", json.dumps(issue_layout))

        job_card = _record("sotrama/tp/print_format/maintenance_job_card/maintenance_job_card.json")
        job_layout = json.loads(job_card["format_data"])
        self.assertEqual(job_card["doc_type"], "Maintenance Job Card")
        self.assertEqual(job_layout["page"]["orientation"], "Portrait")
        serialized = json.dumps(job_layout, ensure_ascii=False)
        self.assertNotIn("E.MNT.03", serialized)
        self.assertNotIn("iso_mnt03", serialized)
        header_fields = [field for column in job_layout["header"]["columns"] for field in column["fields"]]
        metadata = next(field for field in header_fields if field.get("fieldname") == "document_metadata")
        self.assertIn("sotrama_document_metadata", metadata.get("html", ""))

        asset_movement = _record(
            "sotrama/tp/print_format/asset_movement_voucher/asset_movement_voucher.json"
        )
        self.assertEqual(asset_movement["name"], "Asset Movement Voucher")
        self.assertEqual(asset_movement["doc_type"], "Asset Movement")
        self.assertEqual(asset_movement["print_format_builder_beta"], 1)

    def test_maintenance_source_outputs_use_semantic_frappe_record_names(self):
        defaults = json.loads((PACKAGE / "sotrama/print_template_defaults.json").read_text(encoding="utf-8"))
        for row in defaults:
            if row.get("status") != "Active":
                continue
            if row["target_type"] == "Print Format":
                path = PACKAGE / "tp/print_format" / _frappe_scrub(row["target_name"]) / f"{_frappe_scrub(row['target_name'])}.json"
                record = json.loads(path.read_text(encoding="utf-8"))
                with self.subTest(template=row["document_key"]):
                    self.assertEqual(record["name"], row["target_name"])
                    self.assertEqual(record["doc_type"], row["applies_to_doctype"])
                    self.assertEqual(record["print_format_builder_beta"], 1)
                    self.assertEqual(record["standard"], "Yes")
                    self.assertEqual(record["custom_format"], 0)
            elif row["target_type"] == "Report":
                path = PACKAGE / "tp/report" / _frappe_scrub(row["target_name"]) / f"{_frappe_scrub(row['target_name'])}.json"
                record = json.loads(path.read_text(encoding="utf-8"))
                with self.subTest(report=row["document_key"]):
                    self.assertEqual(record["name"], row["target_name"])
                    self.assertEqual(record["report_name"], row["target_name"])
                    self.assertEqual(record["report_type"], "Script Report")
                    self.assertEqual(record["is_standard"], "Yes")
                    self.assertEqual(record["ref_doctype"], row["applies_to_doctype"])

class TestDeskNavigation(unittest.TestCase):
    def test_app_sidebar_and_dock_target_the_same_workspaces(self):
        sidebar = _record("sotrama/sotrama/sidebar/sotrama/sotrama.json")
        self.assertEqual(sidebar["name"], "Sotrama")
        self.assertEqual(sidebar["module"], "Sotrama")
        dock = _record("sotrama/dock/sotrama/sotrama.json")
        self.assertEqual(
            {(item["link_type"], item["link_to"]) for item in dock["items"]},
            {("Workspace", "Sotrama"), ("Workspace", "Sotrama Fleet")},
        )

    def test_fleet_workspace_links_stay_within_the_fleet_roles(self):
        workspace = _record("sotrama/tp/workspace/sotrama_fleet/sotrama_fleet.json")
        self.assertNotIn("HR Manager", {row["role"] for row in workspace["roles"]})
        links = {row.get("link_to") for row in workspace["links"]}
        self.assertNotIn("Fleet Cost Analysis", links)
        self.assertIn("Risk and Opportunity Register", links)
        self.assertNotIn("TP Settings", links)
        cards = {
            block.get("data", {}).get("card_name")
            for block in json.loads(workspace["content"])
            if block.get("type") == "card"
        }
        self.assertEqual(
            cards,
            {"Fleet Operations", "Maintenance & Safety", "Reports & Analysis", "Setup & Masters"},
        )

    def test_fleet_workspace_quick_lists_match_visible_permission_scoped_widgets(self):
        workspace = _record("sotrama/tp/workspace/sotrama_fleet/sotrama_fleet.json")
        quick_lists = {row["label"]: row for row in workspace["quick_lists"]}
        widgets = {
            block["data"]["quick_list_name"]
            for block in json.loads(workspace["content"])
            if block.get("type") == "quick_list"
        }
        self.assertEqual(widgets, set(quick_lists))

        roles = {row["role"] for row in workspace["roles"]}
        catalog = _source("sotrama/locale/fr.po")
        for label, quick_list in quick_lists.items():
            self.assertIn(f'msgid "{label}"\nmsgstr "', catalog)
            doctype = quick_list["document_type"]
            record = _record(
                f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
            )
            fields = _fields(record)
            filters = json.loads(quick_list["quick_list_filter"])
            for fieldname, (operator, values) in filters.items():
                with self.subTest(quick_list=label, field=fieldname):
                    self.assertIn(fieldname, fields)
                    self.assertEqual(operator, "in")
                    if fields[fieldname]["fieldtype"] == "Select":
                        options = set(fields[fieldname]["options"].splitlines())
                        self.assertTrue(set(values).issubset(options))

            readable_roles = {
                row["role"] for row in record["permissions"] if row.get("read")
            }
            self.assertTrue(roles.issubset(readable_roles), f"{doctype} must be readable by workspace roles")
            workshop_permission = next(
                row
                for row in record["permissions"]
                if row["role"] == "Workshop" and row.get("permlevel", 0) == 0
            )
            if doctype == "Operational Task":
                self.assertFalse(
                    workshop_permission.get("create"),
                    "Frappe Quick List must hide Add New for Workshop on Operational Task",
                )
            else:
                self.assertTrue(
                    workshop_permission.get("create"),
                    f"Frappe Quick List should expose Add New for Workshop on {doctype}",
                )

    def test_fleet_workspace_includes_active_breakdown_follow_up(self):
        workspace = _record("sotrama/tp/workspace/sotrama_fleet/sotrama_fleet.json")
        quick_list = next(
            row for row in workspace["quick_lists"]
            if row["label"] == "Active Breakdown Incidents"
        )
        self.assertEqual(quick_list["document_type"], "Breakdown Incident")
        self.assertEqual(
            json.loads(quick_list["quick_list_filter"]),
            {"status": ["in", ["Reported", "Acknowledged", "In Progress"]]},
        )

    def test_fleet_vehicle_dashboard_links_cover_related_operational_history(self):
        vehicle = _record("sotrama/tp/doctype/fleet_vehicle/fleet_vehicle.json")
        self.assertTrue(
            next(row for row in vehicle["fields"] if row.get("fieldname") == "connections_tab").get(
                "show_dashboard"
            ),
            "Fleet Vehicle must expose its standard Connections dashboard tab",
        )
        links = {row["link_doctype"]: row for row in vehicle["links"]}
        expected = {
            "Vehicle Meter Reading": "Meter History",
            "Maintenance Job Card": "Maintenance",
            "Fleet Maintenance Plan": "Maintenance",
            "Breakdown Incident": "Safety",
            "Vehicle Inspection": "Safety",
            "Operational Task": "Operations",
        }
        workspace_roles = {row["role"] for row in _record(
            "sotrama/tp/workspace/sotrama_fleet/sotrama_fleet.json"
        )["roles"]}
        for doctype, group in expected.items():
            with self.subTest(doctype=doctype):
                self.assertEqual(links[doctype]["link_fieldname"], "vehicle")
                self.assertEqual(links[doctype]["group"], group)
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                self.assertIn("vehicle", _fields(record))
                readable_roles = {
                    row["role"] for row in record["permissions"] if row.get("read")
                }
                self.assertTrue(
                    workspace_roles.issubset(readable_roles),
                    f"Vehicle dashboard link {doctype} must remain permission-visible to Fleet workspace roles",
                )

    def test_fleet_driver_dashboard_links_expose_only_operational_history(self):
        driver = _record("sotrama/tp/doctype/fleet_driver/fleet_driver.json")
        self.assertTrue(
            next(row for row in driver["fields"] if row.get("fieldname") == "connections_tab").get(
                "show_dashboard"
            ),
            "Fleet Driver must expose its standard Connections dashboard tab",
        )
        links = {row["link_doctype"]: row for row in driver["links"]}
        expected = {
            "Operational Task": "driver",
            "Maintenance Job Card": "driver_at_time",
            "Vehicle Inspection": "driver",
            "Breakdown Incident": "driver",
        }
        for doctype, fieldname in expected.items():
            with self.subTest(doctype=doctype):
                self.assertEqual(links[doctype]["link_fieldname"], fieldname)
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                self.assertIn(fieldname, _fields(record))
                readable_roles = {
                    row["role"] for row in record["permissions"] if row.get("read")
                }
                self.assertTrue(
                    {"Fleet Manager", "Workshop", "System Manager"}.issubset(readable_roles),
                    f"Fleet Driver dashboard link {doctype} must respect existing Fleet read permissions",
                )
        self.assertNotIn("Employee", links, "Driver dashboard must not expose HR Employee records")

    def test_fleet_master_search_fields_improve_lookup_without_exposing_driver_hr_data(self):
        def search_fields(doctype):
            record = _record(
                f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
            )
            fields = {
                field.strip()
                for field in (record.get("search_fields") or "").split(",")
                if field.strip()
            }
            self.assertTrue(
                fields.issubset(_fields(record)),
                f"{doctype} search_fields must reference existing DocFields",
            )
            return fields

        self.assertTrue(
            {"license_plate", "chassis_no", "engine_no", "vehicle_make", "model"}.issubset(
                search_fields("Fleet Vehicle")
            )
        )
        driver_search = search_fields("Fleet Driver")
        self.assertTrue({"driver_name", "license_number", "license_class"}.issubset(driver_search))
        self.assertTrue(
            {"employee", "national_id", "date_of_birth", "phone", "email", "address"}.isdisjoint(
                driver_search
            ),
            "Fleet Driver search must not expose private HR/contact identifiers",
        )
        meter_reading = _record("sotrama/tp/doctype/vehicle_meter_reading/vehicle_meter_reading.json")
        self.assertEqual(meter_reading["title_field"], "reading_datetime")
        self.assertTrue(meter_reading.get("show_title_field_in_link"))
        self.assertTrue(
            {"vehicle", "meter_type", "source_type"}.issubset(
                search_fields("Vehicle Meter Reading")
            )
        )
        self.assertTrue(
            {"company", "registration_number", "category"}.issubset(
                search_fields("Company Classification")
            )
        )
        logistics_plan = _record("sotrama/tp/doctype/fleet_logistics_plan/fleet_logistics_plan.json")
        self.assertTrue(
            logistics_plan.get("show_name_in_global_search"),
            "Fleet Logistics Plans should be discoverable through Frappe's permission-aware global search",
        )

    def test_company_link_lookup_scripts_are_registered_for_editable_fleet_forms(self):
        hooks = (Path(__file__).resolve().parents[1] / "hooks.py").read_text(encoding="utf-8")
        for doctype, script in {
            "Tool Custody Voucher": "tool_custody_voucher.js",
            "Equipment Register Printout": "equipment_register_printout.js",
            "Risk Opportunity Register Printout": "risk_opportunity_register_printout.js",
        }.items():
            with self.subTest(doctype=doctype):
                self.assertIn(f'"{doctype}": "public/js/{script}"', hooks)

    def test_client_queries_and_mandatory_fields_mirror_server_rules(self):
        hooks = (Path(__file__).resolve().parents[1] / "hooks.py").read_text(encoding="utf-8")
        for doctype, script in {
            "Internal Material Request": "internal_material_request.js",
            "Equipment History Printout": "equipment_history_printout.js",
            "Preventive Maintenance Summary Printout": "preventive_maintenance_summary_printout.js",
        }.items():
            with self.subTest(doctype=doctype):
                self.assertIn(f'"{doctype}": "public/js/{script}"', hooks)
                self.assertTrue(
                    (PACKAGE / "public/js" / script).is_file(),
                    f"doctype_js for {doctype} points to missing {script}",
                )

        internal_fields = _fields(
            _record("sotrama/tp/doctype/internal_material_request/internal_material_request.json")
        )
        self.assertEqual(
            internal_fields["request_type_other"].get("mandatory_depends_on"),
            "eval:doc.request_type == 'Other'",
        )

        risk_fields = _fields(
            _record("sotrama/tp/doctype/risk_opportunity/risk_opportunity.json")
        )
        self.assertEqual(
            risk_fields["residual_probability"].get("mandatory_depends_on"),
            "eval:doc.residual_impact",
        )
        self.assertEqual(
            risk_fields["residual_impact"].get("mandatory_depends_on"),
            "eval:doc.residual_probability",
        )

        custody_fields = _fields(
            _record("sotrama/tp/doctype/tool_custody_voucher/tool_custody_voucher.json")
        )
        for fieldname in ("return_date", "returned_by", "returned_function"):
            with self.subTest(field=fieldname):
                self.assertEqual(
                    custody_fields[fieldname].get("mandatory_depends_on"),
                    "eval:doc.return_stock_entry",
                )

        workflow_source = _source("sotrama/setup/material_request.py")
        self.assertIn(
            "doc.hierarchical_approver and doc.processing_approver and doc.general_manager_approver",
            workflow_source,
            "Submit Request condition must reference the actual approver fieldnames",
        )
        self.assertNotIn(
            "doc.sotrama_hierarchical_approver",
            workflow_source,
            "Submit Request condition must not reference non-existent sotrama_* approver fields",
        )
        for fieldname in (
            "hierarchical_approver",
            "processing_approver",
            "general_manager_approver",
        ):
            with self.subTest(workflow_field=fieldname):
                self.assertIn(fieldname, internal_fields)

        controlled_fields = _fields(
            _record(
                "sotrama/tp/doctype/controlled_document_register/controlled_document_register.json"
            )
        )
        self.assertTrue(
            controlled_fields["status"].get("read_only"),
            "Controlled Document status is system-managed and must not appear editable",
        )

    def test_operational_dashboards_and_thin_lists_reference_real_fields(self):
        dashboards = {
            "maintenance_job_card": (
                "Maintenance Job Card",
                {
                    "Breakdown Incident": "linked_job_card",
                    "Fleet Maintenance Plan": "last_service_job_card",
                },
            ),
            "breakdown_incident": (
                "Breakdown Incident",
                {"Maintenance Job Card": "linked_breakdown_incident"},
            ),
            "fleet_logistics_plan": (
                "Fleet Logistics Plan",
                {"Operational Task": "logistics_plan"},
            ),
            "fleet_maintenance_plan": (
                "Fleet Maintenance Plan",
                {"Maintenance Job Card": "maintenance_schedule"},
            ),
        }
        for scrubbed, (doctype, links) in dashboards.items():
            with self.subTest(doctype=doctype):
                source = _source(
                    f"sotrama/tp/doctype/{scrubbed}/{scrubbed}_dashboard.py"
                )
                self.assertIn("def get_data():", source)
                for target_doctype, fieldname in links.items():
                    self.assertIn(f'"{target_doctype}": "{fieldname}"', source)
                    target = _fields(
                        _record(
                            f"sotrama/tp/doctype/{_frappe_scrub(target_doctype)}/{_frappe_scrub(target_doctype)}.json"
                        )
                    )
                    self.assertIn(fieldname, target)
                    self.assertEqual(target[fieldname].get("options"), doctype)
                    self.assertEqual(target[fieldname].get("fieldtype"), "Link")

        expected_global_search_fields = {
            "Fleet Vehicle": {"license_plate"},
            "Fleet Driver": {"driver_name"},
            "Maintenance Job Card": {"vehicle"},
            "Fleet Maintenance Plan": {"vehicle"},
            "Vehicle Inspection": {"vehicle"},
            "Breakdown Incident": {"vehicle", "location"},
            "Operational Task": {"vehicle", "project"},
            "Company Classification": {"company", "registration_number"},
            "Vehicle Make": {"make_name"},
            "Vehicle Model": {"model_name"},
            "Risk Opportunity": {"risk_description"},
        }
        for doctype, expected_fields in expected_global_search_fields.items():
            with self.subTest(global_search=doctype):
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                self.assertTrue(record.get("show_name_in_global_search"))
                indexed = {
                    field["fieldname"]
                    for field in record["fields"]
                    if field.get("in_global_search")
                }
                self.assertTrue(
                    expected_fields.issubset(indexed),
                    f"{doctype} must expose searchable identifier fields",
                )

        expected_search_fields = {
            "Internal Material Request": {
                "material_request",
                "requester_name",
                "request_type",
            },
            "Tool Custody Voucher": {"custodian_name", "stock_entry"},
            "Risk Opportunity": {"risk_description", "process_reference"},
            "Equipment History Printout": {"vehicle"},
            "Preventive Maintenance Summary Printout": {"vehicle"},
            "Equipment Register Printout": {"company"},
            "Risk Opportunity Register Printout": {"company"},
        }
        for doctype, expected_fields in expected_search_fields.items():
            with self.subTest(search_fields=doctype):
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                declared = {
                    field.strip()
                    for field in (record.get("search_fields") or "").split(",")
                    if field.strip()
                }
                self.assertTrue(
                    expected_fields.issubset(declared),
                    f"{doctype} must be searchable by its human identifiers",
                )
                self.assertTrue(declared.issubset(_fields(record)))

        for doctype in (
            "Controlled Document Register",
            "Fleet Driver",
            "Fleet Logistics Plan",
            "Maintenance Job Type",
            "Fleet Vehicle",
            "Vehicle Make",
            "Vehicle Meter Reading",
            "Vehicle Model",
        ):
            with self.subTest(title_link=doctype):
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                self.assertTrue(record.get("title_field"))
                self.assertTrue(
                    record.get("show_title_field_in_link"),
                    "Link fields must display the human title, not the autoname",
                )

        chart = _record(
            "sotrama/tp/dashboard_chart/maintenance_jobs_opened/maintenance_jobs_opened.json"
        )
        self.assertEqual(chart["document_type"], "Maintenance Job Card")
        job_card_fields = _fields(
            _record(
                "sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.json"
            )
        )
        self.assertIn(chart["based_on"], job_card_fields)
        fleet_workspace = _record(
            "sotrama/tp/workspace/sotrama_fleet/sotrama_fleet.json"
        )
        self.assertEqual(
            {row["chart_name"] for row in fleet_workspace.get("charts", [])},
            {"Maintenance Jobs Opened"},
        )
        chart_blocks = {
            block["data"]["chart_name"]
            for block in json.loads(fleet_workspace["content"])
            if block.get("type") == "chart"
        }
        self.assertEqual(chart_blocks, {"Maintenance Jobs Opened"})

        shortcuts = {
            row["label"]: row for row in fleet_workspace.get("shortcuts", [])
        }
        self.assertEqual(
            set(shortcuts),
            {
                "New Breakdown Incident",
                "New Maintenance Job Card",
                "New Vehicle Inspection",
            },
        )
        shortcut_blocks = {
            block["data"]["shortcut_name"]
            for block in json.loads(fleet_workspace["content"])
            if block.get("type") == "shortcut"
        }
        self.assertEqual(shortcut_blocks, set(shortcuts))
        for label, shortcut in shortcuts.items():
            with self.subTest(shortcut=label):
                self.assertEqual(shortcut["type"], "DocType")
                self.assertEqual(shortcut["doc_view"], "New")
                target = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(shortcut['link_to'])}/{_frappe_scrub(shortcut['link_to'])}.json"
                )
                workshop = next(
                    row
                    for row in target["permissions"]
                    if row["role"] == "Workshop" and row.get("permlevel", 0) == 0
                )
                self.assertTrue(
                    workshop.get("create"),
                    "Fleet shortcuts must only offer creates available to Workshop",
                )

        expected_non_negative = {
            "Fleet Vehicle": {
                "acquisition_value",
                "salvage_value",
                "depreciation_rate",
                "current_odometer",
                "current_engine_hours",
            },
            "Fleet Maintenance Plan": {
                "interval_months",
                "interval_km",
                "interval_hours",
                "last_service_odometer",
                "next_due_odometer",
                "last_service_engine_hours",
                "next_due_engine_hours",
            },
            "Maintenance Job Card": {
                "odometer_before",
                "odometer_after",
                "engine_hours_before",
                "engine_hours_after",
            },
            "Job Card Part": {"quantity", "rate"},
            "Job Card Labour": {"hours", "rate"},
            "Job Card Other Cost": {"amount"},
            "Operational Task": {
                "start_odometer",
                "end_odometer",
                "start_engine_hours",
                "end_engine_hours",
            },
            "TP Settings": {
                "driver_document_alert_days",
                "vehicle_document_alert_days",
                "maintenance_due_alert_days",
            },
        }
        for doctype, expected_fields in expected_non_negative.items():
            with self.subTest(non_negative=doctype):
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                flagged = {
                    field["fieldname"]
                    for field in record["fields"]
                    if field.get("non_negative")
                }
                self.assertTrue(
                    expected_fields.issubset(flagged),
                    f"{doctype} server-guarded numerics must set non_negative",
                )

        for doctype in (
            "Vehicle Make",
            "Vehicle Model",
            "Maintenance Job Type",
            "Fleet Vehicle",
        ):
            with self.subTest(allow_import=doctype):
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                self.assertEqual(record.get("allow_import"), 1)
                import_roles = {
                    row["role"]
                    for row in record["permissions"]
                    if row.get("import")
                }
                self.assertEqual(import_roles, {"Fleet Manager"})

        inspection_item_fields = _fields(
            _record("sotrama/tp/doctype/inspection_item/inspection_item.json")
        )
        self.assertTrue(
            inspection_item_fields["remarks"].get("in_list_view"),
            "Defective rows require remarks inline in the checklist grid",
        )

        part_fields = _fields(
            _record("sotrama/tp/doctype/job_card_part/job_card_part.json")
        )
        self.assertEqual(part_fields["item_name"].get("fetch_from"), "item.item_name")
        self.assertEqual(part_fields["uom"].get("fetch_from"), "item.stock_uom")
        self.assertTrue(
            part_fields["uom"].get("fetch_if_empty"),
            "UOM must stay editable after the Item fetch (override preserved on save)",
        )
        self.assertFalse(
            part_fields["item_name"].get("fetch_if_empty"),
            "Read-only Item Name must always refresh from the selected Item",
        )

        vehicle_record = _record(
            "sotrama/tp/doctype/fleet_vehicle/fleet_vehicle.json"
        )
        self.assertEqual(vehicle_record.get("image_field"), "vehicle_photo")
        self.assertEqual(
            _fields(vehicle_record)["vehicle_photo"].get("fieldtype"),
            "Attach Image",
        )

        fleet_cost_report = _record(
            "sotrama/tp/report/fleet_cost_analysis/fleet_cost_analysis.json"
        )
        self.assertEqual(fleet_cost_report.get("add_total_row"), 1)
        fleet_cost_source = _source(
            "sotrama/tp/report/fleet_cost_analysis/fleet_cost_analysis.py"
        )
        self.assertEqual(fleet_cost_source.count('"disable_total": True'), 2)
        self.assertIn('"vehicle": _("Total")', fleet_cost_source)

        catalog = _source("sotrama/locale/fr.po")
        msgids = _po_msgids(catalog)
        python_literals: set[str] = set()
        for py_path in sorted(PACKAGE.rglob("*.py")):
            if "tests" in py_path.parts or "__pycache__" in py_path.parts:
                continue
            tree = ast.parse(py_path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and getattr(node.func, "id", None) == "_"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                    and node.args[0].value.strip()
                ):
                    python_literals.add(node.args[0].value)
        self.assertTrue(
            python_literals.issubset(msgids),
            "Python _() strings missing from fr.po: "
            f"{sorted(python_literals - msgids)}",
        )
        msgids = set(re.findall(r'msgid "((?:[^"\\]|\\.)*)"', catalog))
        for script in sorted((PACKAGE / "public/js").glob("*.js")):
            with self.subTest(javascript_catalog=script.name):
                source = script.read_text(encoding="utf-8")
                literals = {
                    (match.group(1) or match.group(2)).replace("\\'", "'")
                    for match in re.finditer(
                        r"__\(\s*'([^']+)'|__\(\s*\"([^\"]+)\"", source
                    )
                }
                self.assertTrue(
                    literals.issubset(msgids),
                    f"{script.name} strings missing from fr.po: "
                    f"{sorted(literals - msgids)}",
                )

        for doctype in ("Vehicle Make", "Vehicle Model", "Maintenance Job Type"):
            with self.subTest(quick_entry=doctype):
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                self.assertEqual(record.get("quick_entry"), 1)
                self.assertFalse(
                    any(
                        field.get("fieldtype") == "Table"
                        for field in record["fields"]
                    ),
                    "Quick Entry is only safe without child tables",
                )
        job_type_record = _record(
            "sotrama/tp/doctype/maintenance_job_type/maintenance_job_type.json"
        )
        self.assertTrue(
            _fields(job_type_record)["standard_labour_hours"].get(
                "allow_in_quick_entry"
            ),
            "Quick-created job types must capture standard labour hours inline",
        )

        classification_record = _record(
            "sotrama/tp/doctype/company_classification/company_classification.json"
        )
        self.assertFalse(
            classification_record.get("is_submittable"),
            "Company Classification is a registry record with no submit lifecycle",
        )

        risk_record = _record(
            "sotrama/tp/doctype/risk_opportunity/risk_opportunity.json"
        )
        self.assertEqual(risk_record.get("icon"), "triangle-alert")

        inspection_fields = _fields(
            _record("sotrama/tp/doctype/vehicle_inspection/vehicle_inspection.json")
        )
        self.assertTrue(
            inspection_fields["overall_status"].get("in_standard_filter"),
            "Follow-up filtering used by the Fleet quick list must be a standard list filter",
        )

        job_card_record = _record(
            "sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.json"
        )
        for fieldname in ("parts_used", "labour_lines"):
            with self.subTest(allow_bulk_edit=fieldname):
                self.assertTrue(
                    _fields(job_card_record)[fieldname].get("allow_bulk_edit")
                )
        logistics_record = _record(
            "sotrama/tp/doctype/fleet_logistics_plan/fleet_logistics_plan.json"
        )
        self.assertTrue(
            _fields(logistics_record)["allocations"].get("allow_bulk_edit")
        )

        tp_settings_fields = _fields(
            _record("sotrama/tp/doctype/tp_settings/tp_settings.json")
        )
        for fieldname in (
            "default_company",
            "default_department",
            "default_cost_center",
            "company_defaults",
            "require_active_employee_for_active_driver",
            "driver_document_alert_days",
            "vehicle_document_alert_days",
            "maintenance_due_alert_days",
        ):
            with self.subTest(tp_settings_description=fieldname):
                description = tp_settings_fields[fieldname].get("description") or ""
                self.assertTrue(description, f"{fieldname} must document its effect")
                self.assertIn(description, _po_msgids(catalog))

        for doctype in (
            "Fleet Driver",
            "Company Classification",
            "Tool Custody Voucher",
            "Fleet Logistics Plan",
            "Fleet Vehicle",
            "Equipment Register Printout",
            "Risk Opportunity Register Printout",
        ):
            with self.subTest(remember_company=doctype):
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                self.assertTrue(
                    _fields(record)["company"].get("remember_last_selected_value")
                )
        model_record = _record(
            "sotrama/tp/doctype/vehicle_model/vehicle_model.json"
        )
        self.assertEqual(
            _fields(model_record)["vehicle_make"].get("link_filters"),
            [["Vehicle Make", "active", "=", 1]],
        )

        expected_bold_fields = {
            "Maintenance Job Card": {"estimated_total_cost", "total_cost"},
            "Breakdown Incident": {"downtime_hours"},
            "Operational Task": {"actual_hours", "distance_covered"},
        }
        for doctype, expected_fields in expected_bold_fields.items():
            with self.subTest(bold=doctype):
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                flagged = {
                    field["fieldname"]
                    for field in record["fields"]
                    if field.get("bold")
                }
                self.assertTrue(expected_fields.issubset(flagged))

        expected_date_defaults = {
            "Breakdown Incident": ("incident_date", "Now"),
            "Maintenance Job Card": ("job_date", "Today"),
            "Operational Task": ("task_date", "Today"),
            "Vehicle Inspection": ("inspection_date", "Today"),
        }
        for doctype, (fieldname, expected_default) in expected_date_defaults.items():
            with self.subTest(date_default=doctype):
                record = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(doctype)}/{_frappe_scrub(doctype)}.json"
                )
                self.assertEqual(
                    _fields(record)[fieldname].get("default"), expected_default
                )

        internal_fields = _fields(
            _record("sotrama/tp/doctype/internal_material_request/internal_material_request.json")
        )
        self.assertTrue(
            {
                "company",
                "material_request",
                "request_type",
                "requester_name",
            }.issubset(
                {
                    name
                    for name, field in internal_fields.items()
                    if field.get("in_list_view")
                }
            )
        )
        custody_fields = _fields(
            _record("sotrama/tp/doctype/tool_custody_voucher/tool_custody_voucher.json")
        )
        self.assertTrue(
            {"company", "status", "issue_date", "custodian_name"}.issubset(
                {
                    name
                    for name, field in custody_fields.items()
                    if field.get("in_list_view")
                }
            )
        )

    def test_fleet_workflow_sections_and_due_fields_are_conditionally_visible(self):
        breakdown = _record("sotrama/tp/doctype/breakdown_incident/breakdown_incident.json")
        job_card = _record("sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.json")
        task = _record("sotrama/tp/doctype/operational_task/operational_task.json")
        plan = _record("sotrama/tp/doctype/fleet_maintenance_plan/fleet_maintenance_plan.json")

        def field(record, fieldname):
            return next(row for row in record["fields"] if row.get("fieldname") == fieldname)

        self.assertIn("doc.status == 'Resolved'", field(breakdown, "section_resolution")["depends_on"])
        self.assertIn("doc.status == 'Completed'", field(job_card, "section_signoff")["depends_on"])
        self.assertEqual(field(task, "section_logistics_visa")["depends_on"], "eval:doc.logistics_plan")
        self.assertEqual(field(plan, "next_due_date")["depends_on"], "eval:doc.schedule_type == 'Calendar'")
        self.assertEqual(field(plan, "next_due_odometer")["depends_on"], "eval:doc.schedule_type == 'Mileage'")

    def test_report_workspace_is_manager_only(self):
        workspace = _record(
            "sotrama/tp/workspace/fleet_management_reports/fleet_management_reports.json"
        )
        self.assertEqual({row["role"] for row in workspace["roles"]}, {"Fleet Manager", "System Manager"})
        links = {row.get("link_to") for row in workspace["links"]}
        self.assertIn("Fleet Cost Analysis", links)
        self.assertNotIn("Risk and Opportunity Register", links)
        self.assertNotIn("Company Classification", links)
        cards = {
            block.get("data", {}).get("card_name")
            for block in json.loads(workspace["content"])
            if block.get("type") == "card"
        }
        self.assertEqual(cards, {"Fleet Analysis"})

    def test_risk_register_remains_available_from_the_shared_fleet_workspace(self):
        workspace = _record("sotrama/tp/workspace/sotrama_fleet/sotrama_fleet.json")
        links = {item.get("link_to") for item in workspace["links"]}
        self.assertIn("Risk and Opportunity Register", links)
        self.assertNotIn("Fleet Cost Analysis", links)
        report = _record(
            "sotrama/tp/report/risk_and_opportunity_register/risk_and_opportunity_register.json"
        )
        self.assertTrue(
            {"Fleet Manager", "System Manager", "Workshop"}.issubset(
                {row["role"] for row in report["roles"]}
            )
        )

    def test_workshop_report_roles_have_reference_doctype_report_permission(self):
        reports = (
            ("Equipment History", "Fleet Vehicle"),
            ("Equipment Register", "Fleet Vehicle"),
            ("Upcoming Document Expiries", "Fleet Vehicle"),
            ("Preventive Maintenance Summary", "Fleet Maintenance Plan"),
            ("Risk and Opportunity Register", "Risk Opportunity"),
        )
        for report_name, ref_doctype in reports:
            with self.subTest(report=report_name, ref_doctype=ref_doctype):
                report = _record(
                    f"sotrama/tp/report/{_frappe_scrub(report_name)}/{_frappe_scrub(report_name)}.json"
                )
                self.assertIn("Workshop", {row["role"] for row in report["roles"]})
                doctype = _record(
                    f"sotrama/tp/doctype/{_frappe_scrub(ref_doctype)}/{_frappe_scrub(ref_doctype)}.json"
                )
                workshop_permission = next(
                    row
                    for row in doctype["permissions"]
                    if row["role"] == "Workshop" and row.get("permlevel", 0) == 0
                )
                self.assertTrue(
                    workshop_permission.get("report"),
                    f"Workshop needs report permission on {ref_doctype} to run {report_name}",
                )

    def test_controlled_document_register_is_hidden_until_revision_workflow_is_ready(self):
        workspace = _record("sotrama/tp/workspace/sotrama_fleet/sotrama_fleet.json")
        links = {item.get("link_to") for item in workspace["links"]}
        self.assertNotIn("Controlled Document Register", links)
        setup_card = next(
            item for item in workspace["links"] if item.get("label") == "Setup & Masters"
        )
        self.assertEqual(setup_card["link_count"], 3)

    def test_expiry_report_is_available_to_the_workshop(self):
        report = _record(
            "sotrama/tp/report/upcoming_document_expiries/upcoming_document_expiries.json"
        )
        self.assertIn("Workshop", {row["role"] for row in report["roles"]})

    def test_maintenance_source_reports_are_available_in_the_fleet_workspace(self):
        workspace = _record("sotrama/tp/workspace/sotrama_fleet/sotrama_fleet.json")
        links = {item.get("link_to") for item in workspace["links"]}
        self.assertTrue({"Equipment Register", "Preventive Maintenance Summary", "Equipment History"}.issubset(links))
        reports_card = next(item for item in workspace["links"] if item.get("label") == "Reports & Analysis")
        self.assertEqual(reports_card["link_count"], 5)
        self.assertEqual(len({item.get("link_to") for item in workspace["links"] if item.get("link_to") in {"Equipment Register", "Preventive Maintenance Summary", "Equipment History"}}), 3)

    def test_maintenance_reports_use_frappe_permission_scoped_queries(self):
        for folder in (
            "equipment_register",
            "preventive_maintenance_summary",
            "equipment_history",
        ):
            source = _source(f"sotrama/tp/report/{folder}/{folder}.py")
            self.assertIn("frappe.get_list(", source, folder)
            if folder == "equipment_history":
                self.assertIn('"vehicle", "in", list(vehicle_map)', source)
                self.assertIn('"parent": ["in", names]', source)
            self.assertNotIn("frappe.get_all(\"Fleet Vehicle\"", source, folder)

    def test_new_maintenance_prints_use_only_real_doctype_fields(self):
        cases = {
            "maintenance_job_card": "maintenance_job_card",
        }
        for folder, doctype in cases.items():
            record = _record(f"sotrama/tp/print_format/{folder}/{folder}.json")
            fieldnames = set(_fields(_record(f"sotrama/tp/doctype/{doctype}/{doctype}.json")))
            layout = json.loads(record["format_data"])
            referenced = {
                field["fieldname"]
                for section in layout["sections"]
                for column in section["columns"]
                for field in column["fields"]
                if not field.get("custom")
            }
            if "header" in layout:
                referenced.update(
                    field["fieldname"]
                    for column in layout["header"]["columns"]
                    for field in column["fields"]
                    if not field.get("custom")
                )
            self.assertTrue(referenced.issubset(fieldnames), f"{folder}: {referenced - fieldnames}")

    def test_french_translation_catalog_is_valid_and_includes_maintenance_print_labels(self):
        catalog_path = PACKAGE / "locale" / "fr.po"
        catalog = catalog_path.read_text(encoding="utf-8")
        self.assertTrue(catalog.lstrip().startswith('msgid ""'))
        self.assertFalse((PACKAGE / "translations" / "fr.csv").exists())

        translations = {}
        entries = re.findall(
            r'(?ms)^msgid ("(?:\\.|[^"\\])*")\nmsgstr ("(?:\\.|[^"\\])*")\n',
            catalog,
        )
        for source, translated in entries:
            translations[json.loads(source)] = json.loads(translated)

        for source in (
            "Active Operational Tasks",
            "Active Breakdown Incidents",
            "Meter History",
            "Assignments",
            "Connections",
            "Maintenance",
            "Safety",
            "Operations",
            "Unable to load company defaults. Check TP Settings access and try again.",
            "Unable to load the default Company. Select a Company manually or check TP Settings access.",
            "Could not confirm the Employee-link requirement from TP Settings. The field is marked required until the setting can be checked again.",
            "Unable to verify the selected reading. Check your connection and try again.",
            "This lookup is available only for Company filters.",
            "Unsupported Company lookup context.",
            "Equipment Register",
            "Preventive Maintenance Summary",
            "Equipment History",
            "Inspections Requiring Follow-up",
            "Maintenance Jobs to Follow",
            "Document Reference",
            "Revision",
            "Print Templates",
            "Template Key",
            "Document Title",
            "Depositor Name",
            "Recipient Name",
            "Recipient Function",
            "Depositor Signature",
            "Recipient Signature",
            "Storekeeper Signature",
            "Receiving Warehouse",
            "Select the Vehicle and Meter Type first, then choose an approved reading that has not already been superseded.",
        ):
            with self.subTest(source=source):
                self.assertIn(source, translations)
                self.assertTrue(translations[source])
                self.assertNotIn("?", translations[source])

    def test_maintenance_report_metadata_is_standard_and_uses_existing_report_roles(self):
        reports = {
            "Equipment Register": "equipment_register",
            "Preventive Maintenance Summary": "preventive_maintenance_summary",
            "Equipment History": "equipment_history",
            "Risk and Opportunity Register": "risk_and_opportunity_register",
        }
        for name, folder in reports.items():
            report = _record(f"sotrama/tp/report/{folder}/{folder}.json")
            with self.subTest(report=name):
                self.assertEqual(report["is_standard"], "Yes")
                self.assertEqual(report["name"], name)
                self.assertEqual(report["report_name"], name)
                self.assertEqual(report["report_type"], "Script Report")
                self.assertNotIn("query_report", report)
                self.assertNotIn("ref_report_type", report)
                self.assertEqual(
                    {row["role"] for row in report["roles"]},
                    {"Fleet Manager", "System Manager", "Workshop"},
                )

    def test_tp_sidebar_only_exposes_workspace_entry_points(self):
        sidebar = _record("sotrama/tp/sidebar/tp/tp.json")
        links = {row.get("link_to") for row in sidebar["items"]}
        for hidden in (
            "Fleet Cost Analysis",
            "Upcoming Document Expiries",
            "Company Classification",
            "TP Settings",
        ):
            self.assertNotIn(hidden, links)
        self.assertTrue(
            any(
                row.get("link_type") == "Workspace" and row.get("link_to") == "Fleet Management Reports"
                for row in sidebar["items"]
            )
        )

    def test_parent_workspace_keeps_setup_links_only(self):
        workspace = _record("sotrama/sotrama/workspace/sotrama/sotrama.json")
        links = [row for row in workspace["links"] if row.get("type") == "Link"]
        self.assertEqual(
            {row.get("link_to") for row in links},
            {"Company", "Designation", "Sotrama Settings", "TP Settings"},
        )
        self.assertTrue(all(row.get("link_type") in {"DocType", "Page", "Report"} for row in links))
        self.assertFalse(any(row.get("link_to") == "Algerian Localization" for row in links))


class TestSchedulerContracts(unittest.TestCase):
    PATHS = (
        "sotrama/tp/scheduler/common.py",
        "sotrama/tp/scheduler/documents.py",
        "sotrama/tp/scheduler/maintenance.py",
        "sotrama/tp/scheduler/drivers.py",
    )

    def setUp(self):
        self.source = "\n".join(_source(path) for path in self.PATHS)
        self.tree = ast.parse(self.source)

    def test_role_lookups_are_memoised_per_run(self):
        self.assertIn("def _user_for_role(", self.source)
        self.assertIn("role_users_cache=None", self.source)
        self.assertIn("known_existing=False", self.source)

    def test_alert_recipients_are_scoped_to_the_doctype_they_can_read(self):
        scopes = {
            (call.args[0].value, call.args[1].value)
            for call in ast.walk(self.tree)
            if isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id == "_user_for_role"
            and len(call.args) >= 2
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[1], ast.Constant)
        }
        self.assertLessEqual(
            {
                ("Fleet Manager", "Fleet Vehicle"),
                ("Fleet Manager", "Fleet Maintenance Plan"),
                ("Fleet Manager", "Fleet Driver"),
                ("HR Manager", "Fleet Driver"),
            },
            scopes,
        )

    def test_driver_alerts_do_not_disclose_licence_data(self):
        self.assertIn('fields=["name", "driver_name", "license_expiry", "safety_training_expiry"]', self.source)
        self.assertNotIn("(License: {1})", self.source)
        self.assertIn('"Driver {0} safety training expires on {1}."', self.source)


# frappe/__init__.py: an explicit methods list wins, and GET implies QUERY.
DEFAULT_WHITELIST_METHODS = ("GET", "POST", "PUT", "DELETE", "QUERY")


def _endpoint_name(path: Path) -> str:
    return ".".join(path.relative_to(APP_ROOT).with_suffix("").parts)


def _whitelisted_endpoints() -> dict[str, tuple[str, ...]]:
    """Resolve every whitelisted endpoint the way frappe.whitelist() does.

    frappe.handler.is_valid_http_method() enforces the verbs registered for the
    function that is actually called, so an override must repeat the restriction
    upstream declares instead of falling back to every verb.
    """
    endpoints = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for decorator in node.decorator_list:
                if not (
                    isinstance(decorator, ast.Call)
                    and getattr(decorator.func, "attr", "") == "whitelist"
                ):
                    continue
                declared = None
                for keyword in decorator.keywords:
                    if keyword.arg == "methods":
                        declared = tuple(ast.literal_eval(keyword.value))
                resolved = declared or DEFAULT_WHITELIST_METHODS
                if "GET" in resolved and "QUERY" not in resolved:
                    resolved = (*resolved, "QUERY")
                endpoints[f"{_endpoint_name(path)}.{node.name}"] = resolved
    return endpoints


class TestWhitelistedEndpointContracts(unittest.TestCase):
    """Which HTTP verbs each whitelisted endpoint exposes to the browser."""

    EXPECTED_METHODS = {
        "sotrama.permissions.getdoc_with_driver_attachment_filter": DEFAULT_WHITELIST_METHODS,
        "sotrama.permissions.get_docinfo_with_driver_attachment_filter": DEFAULT_WHITELIST_METHODS,
        "sotrama.permissions.get_filtered_attachments_with_driver_attachment_filter": DEFAULT_WHITELIST_METHODS,
        "sotrama.permissions.get_value_with_tp_settings_field_permissions": DEFAULT_WHITELIST_METHODS,
        "sotrama.permissions.get_list_with_tp_settings_permissions": DEFAULT_WHITELIST_METHODS,
        "sotrama.permissions.get_single_value_with_tp_settings_field_permissions": DEFAULT_WHITELIST_METHODS,
        "sotrama.permissions.validate_link_and_fetch_without_tp_settings_singleton": ("GET", "QUERY"),
        "sotrama.sotrama.doctype.sotrama_settings.sotrama_settings.create_missing_public_works_designations": (
            "POST",
        ),
        "sotrama.tp.doctype.breakdown_incident.breakdown_incident.update_breakdown_status": ("POST",),
        "sotrama.tp.doctype.fleet_driver.fleet_driver.update_driver_status": ("POST",),
        "sotrama.tp.doctype.fleet_maintenance_plan.fleet_maintenance_plan.update_fleet_maintenance_plan_status": (
            "POST",
        ),
        "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.search_workshop_employees": DEFAULT_WHITELIST_METHODS,
        "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.get_workshop_employee_name": DEFAULT_WHITELIST_METHODS,
        "sotrama.tp.doctype.maintenance_job_card.maintenance_job_card.approve_return_to_service": (
            "POST",
        ),
        "sotrama.tp.doctype.operational_task.operational_task.get_logistics_plan_allocations": DEFAULT_WHITELIST_METHODS,
        "sotrama.tp.settings.get_tp_company_defaults": DEFAULT_WHITELIST_METHODS,
        "sotrama.tp.settings.get_tp_default_company": DEFAULT_WHITELIST_METHODS,
        "sotrama.tp.settings.search_fleet_report_companies": DEFAULT_WHITELIST_METHODS,
        "sotrama.tp.report.risk_and_opportunity_register.risk_and_opportunity_register.search_risk_opportunity_companies": DEFAULT_WHITELIST_METHODS,
        "sotrama.tp.settings.search_vehicle_companies": DEFAULT_WHITELIST_METHODS,
        "sotrama.tp.settings.search_driver_companies": DEFAULT_WHITELIST_METHODS,
        "sotrama.tp.settings.search_company_classification_companies": DEFAULT_WHITELIST_METHODS,
        "sotrama.tp.settings.search_companies_for_doctype": ("GET", "QUERY"),
    }

    def test_every_whitelisted_endpoint_has_a_reviewed_http_contract(self):
        endpoints = _whitelisted_endpoints()
        self.assertEqual(
            set(endpoints),
            set(self.EXPECTED_METHODS),
            "A whitelisted endpoint was added or removed; classify the HTTP methods it exposes",
        )

    def test_endpoints_keep_their_reviewed_http_methods(self):
        endpoints = _whitelisted_endpoints()
        for endpoint, methods in self.EXPECTED_METHODS.items():
            with self.subTest(endpoint=endpoint):
                self.assertEqual(endpoints[endpoint], methods)

    def test_overrides_repeat_the_upstream_http_restriction(self):
        # frappe.client.validate_link_and_fetch is @frappe.whitelist(methods=["GET", "QUERY"])
        # upstream; frappe.handler checks the verbs of the override it calls, so
        # a bare @frappe.whitelist() would let DELETE through.
        self.assertEqual(
            _whitelisted_endpoints()[
                "sotrama.permissions.validate_link_and_fetch_without_tp_settings_singleton"
            ],
            ("GET", "QUERY"),
        )


class TestServerMessages(unittest.TestCase):
    def test_msgprint_takes_its_message_positionally(self):
        for path in PACKAGE.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                function = node.func
                if not (isinstance(function, ast.Attribute) and function.attr == "msgprint"):
                    continue
                with self.subTest(path=path.relative_to(APP_ROOT).as_posix(), line=node.lineno):
                    self.assertNotIn(
                        "message",
                        [keyword.arg for keyword in node.keywords],
                        "Frappe 16 msgprint takes its message as the first positional argument",
                    )


SOURCE_FRAGMENTS: dict[str, tuple[str, ...]] = {
    "sotrama/public/js/sotrama_settings.js": (
        "Import Missing BTPH Job Titles",
        "frappe.confirm(",
    ),
    "sotrama/sotrama/doctype/sotrama_settings/sotrama_settings.py": (
        "@frappe.whitelist(methods=[\"POST\"])\ndef create_missing_public_works_designations",
        "frappe.only_for(SOTRAMA_SETTINGS_ROLES)",
        "frappe.has_permission(\"Designation\", \"create\", throw=True)",
    ),
    "sotrama/public/js/job_card.js": (
        "schedule_type === 'Operating Hours'",
        "set_df_property('engine_hours_after', 'reqd'",
        "frm.perm?.[0]?.create",
        "frm.perm?.[0]?.write",
        "Add Spare Part (Item)",
        "Add Mechanic (Employee)",
        "search_workshop_employees",
        "get_workshop_employee_name",
        "parts_used_delete",
        "labour_lines_delete",
        "other_costs_delete",
        "approve_return_to_service",
    ),
    "sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.py": (
        "self._validate_labour_lines()",
        "employee.company != self.company",
        "frappe.only_for([\"System Manager\", \"Fleet Manager\", \"Workshop\"])",
        "fields=[\"name\", \"employee_name\", \"designation\"]",
        "_apply_stock_entry_valuation",
        "stock_entry.total_outgoing_value",
        '"stock_entry",',
        '"linked_maintenance_schedule",',
        "estimated_parts_cost",
        "validate_stock_entry_cancellation",
        "approve_return_to_service",
        "return_to_service_status",
        "@frappe.whitelist(methods=[\"POST\"])\ndef approve_return_to_service",
        "validate_linked_document_read_permission(",
        "\"Breakdown Incident\", incident_name",
        "validate_company_access(company, \"Employee\")",
        "validate_company_access(company, \"Fleet Vehicle\")",
        "target_doctype = filters.get(\"target_doctype\")",
        "_validate_workshop_employee_lookup_access(",
        "self.company, \"Maintenance Job Card\"",
        "_validate_breakdown_links",
        "frappe.flags.get(\"in_breakdown_job_card_creation\")",
        "_validate_other_costs",
        "row.mechanic_name = None",
        "in_return_to_service_approval_for",
        "doc.technician_signoff_by == frappe.session.user",
        "doc._validate_functional_test_result()",
        "frappe.get_doc(\"Maintenance Job Card\", job_card_name, for_update=True)",
        '"return_to_service_notes",',
    ),
    "sotrama/public/js/driver.js": (
        "set_df_property('employee', 'read_only'",
        "values.email = message.company_email",
    ),
    "sotrama/tp/doctype/fleet_driver/fleet_driver.py": (
        "frappe.only_for(DRIVER_EMPLOYEE_ROLES)",
        "@frappe.whitelist(methods=[\"POST\"])\ndef update_driver_status",
        "DRIVER_STATUS_TRANSITIONS",
        "_validate_company_ownership",
        "prevent_submitted_company_change(",
    ),
    "sotrama/public/js/inspection.js": (
        "frm.perm?.[0]?.create",
        "frm.perm?.[0]?.write",
        "Add Custom Check",
        "new frappe.ui.Dialog",
        "inspection_items_add",
        "inspection_items_delete",
        "search_workshop_employees",
        "row.is_safety_critical = check.is_safety_critical ? 1 : 0",
        "target_doctype: 'Vehicle Inspection'",
    ),
    "sotrama/tp/doctype/vehicle_inspection/vehicle_inspection.py": (
        "_validate_items(require_completed=True)",
        "def before_cancel",
        "has_critical_defect",
        "\"Conditional Pass\"",
        "_enforce_safety_critical_flags",
        "_ensure_standard_checklist",
        "STANDARD_INSPECTION_CHECKS",
        "_validate_supervisor",
        "Only an Active Driver can be assigned",
        "_validate_system_managed_fields",
        "validate_company_access(vehicle_company, \"Fleet Vehicle\")",
    ),
    "sotrama/tp/doctype/fleet_vehicle/fleet_vehicle.py": (
        "_update_vehicle_document_statuses()",
        "self._validate_company_links()",
        "_validate_safety_hold",
        "_validate_company_ownership",
        "prevent_submitted_company_change(",
        "get_open_vehicle_safety_holds",
        "getattr(self, \"_action\", None) == \"submit\"",
    ),
    "sotrama/tp/doctype/vehicle_document/vehicle_document.py": (
        "get_vehicle_document_status",
    ),
    "sotrama/tp/report/upcoming_document_expiries/upcoming_document_expiries.py": (
        "get_vehicle_document_status(document.expiry_date, alert_days, current_date)",
    ),
    "sotrama/patches/v1_4/initial_data_cleanup.py": (
        "refresh_vehicle_document_statuses()",
        "migrate_driver_private_attachments()",
        "remediate_fleet_alert_todo_assignments()",
    ),
    "sotrama/tp/scheduler/documents.py": (
        "Vehicle Document Row: {doc.name} | Expiry: {doc.expiry_date}",
        "\"status\", \"Closed\", update_modified=False",
    ),
    "sotrama/public/js/operational_task.js": (
        "search_workshop_employees",
        "target_doctype: 'Operational Task'",
    ),
    "sotrama/hooks.py": (
        "\"Operational Task\": \"public/js/operational_task.js\"",
        "\"Stock Entry\"",
        "\"Fleet Logistics Plan\": \"public/js/fleet_logistics_plan.js\"",
        "\"frappe.client.get_single_value\": \"sotrama.permissions.get_single_value_with_tp_settings_field_permissions\"",
        "\"frappe.client.get_value\": \"sotrama.permissions.get_value_with_tp_settings_field_permissions\"",
        "\"frappe.client.get_list\": \"sotrama.permissions.get_list_with_tp_settings_permissions\"",
        "\"frappe.client.validate_link_and_fetch\": \"sotrama.permissions.validate_link_and_fetch_without_tp_settings_singleton\"",
        "\"DocShare\": {",
        "\"before_insert\": \"sotrama.permissions.prevent_unsafe_fleet_docsharing\"",
        "\"before_save\": \"sotrama.permissions.prevent_unsafe_fleet_docsharing\"",
        "\"Company Classification\": {",
        "\"on_trash\": \"sotrama.tp.validation.prevent_submitted_fleet_record_deletion\"",
        "\"File\": \"sotrama.permissions.file_has_permission\"",
        "\"File\": \"sotrama.permissions.file_query_conditions\"",
        "\"Driver Compliance Record\": \"sotrama.permissions.driver_compliance_record_query_conditions\"",
        "\"File\": \"sotrama.overrides.file.DriverPrivateFileMixin\"",
        "\"frappe.desk.form.load.getdoc\": \"sotrama.permissions.getdoc_with_driver_attachment_filter\"",
        "\"frappe.desk.form.load.get_docinfo\": \"sotrama.permissions.get_docinfo_with_driver_attachment_filter\"",
        "\"frappe.desk.form.load.get_filtered_attachments\": \"sotrama.permissions.get_filtered_attachments_with_driver_attachment_filter\"",
        "\"sotrama.permissions.secure_driver_private_attachment\"",
        "\"sotrama.permissions.secure_company_scoped_fleet_attachment\"",
        "\"before_validate\": \"sotrama.permissions.secure_company_scoped_fleet_attachment\"",
        "\"before_insert\": \"sotrama.permissions.secure_driver_private_attachment\"",
        "\"before_save\": \"sotrama.permissions.secure_driver_private_attachment\"",
        "\"sotrama.permissions.remove_unsafe_fleet_docshares_for_file\"",
        "\"after_insert\": \"sotrama.permissions.secure_driver_private_attachment\"",
        "after_migrate = \"sotrama.setup.install.recover_incomplete_install\"",
        "never_skip_patches",
        "\"after_delete\": \"sotrama.permissions.remove_unsafe_fleet_docshares_for_user\"",
        "\"on_update\": \"sotrama.permissions.remove_unsafe_fleet_docshares_for_user\"",
        "\"Has Role\": {",
        "\"on_update_after_submit\": \"sotrama.permissions.remove_unsafe_fleet_docshares_for_document\"",
        "\"after_delete\": \"sotrama.permissions.remove_unsafe_fleet_docshares_for_document\"",
    ),
    "sotrama/tp/doctype/operational_task/operational_task.py": (
        "_validate_supervisor",
        "_validate_ready_for_submission",
        "_populate_start_meter_readings",
        "get_meter_reading_at",
        "_validate_completion_readings",
        "getattr(self, \"_action\", None) == \"submit\"",
        "validate_company_access(project_company, \"Project\")",
        "_validate_transport_regulatory_applicability",
        "_validate_transport_authority_evidence",
    ),
    "sotrama/tp/doctype/breakdown_incident/breakdown_incident.py": (
        "@frappe.whitelist(methods=[\"POST\"])\ndef update_breakdown_status",
        "self.status not in (\"Resolved\", \"Closed\")",
        "_validate_system_managed_fields",
        "Resolution Notes are required",
        "BREAKDOWN_STATUS_TRANSITIONS",
        "frappe.flags.in_breakdown_job_card_creation = True",
    ),
    "sotrama/tp/doctype/fleet_maintenance_plan/fleet_maintenance_plan.py": (
        "@frappe.whitelist(methods=[\"POST\"])\ndef update_fleet_maintenance_plan_status",
        "def before_cancel(self)",
        "FLEET_MAINTENANCE_PLAN_STATUS_TRANSITIONS",
        "Record the last service odometer before completing",
        "frappe.flags.get(\"in_fleet_maintenance_plan_generation\")",
        "frappe.flags.in_fleet_maintenance_plan_generation = True",
    ),
    "sotrama/tp/validation.py": (
        "def get_open_vehicle_safety_holds",
        "def prevent_submitted_company_change",
        "current driving licence number, category and expiry",
        "def prevent_submitted_fleet_record_deletion",
        "validate_linked_document_read_permission",
        "validate_company_access(driver.company, \"Fleet Driver\")",
        "validate_company_access(driver.company, \"Employee\")",
    ),
    "sotrama/tp/doctype/tp_settings/tp_settings.py": (
        "_validate_company_defaults_permissions",
    ),
    "sotrama/tp/settings.py": (
        "def get_tp_default_company",
        "validate_company_access(company, applicable_for)",
        "_get_accessible_company_default",
        "frappe.has_permission(doctype, \"read\", doc=value)",
        "frappe.has_permission(\"Fleet Vehicle\", \"create\", throw=True)",
        "frappe.has_permission(applicable_for, \"create\", throw=True)",
        "def validate_company_access",
        "get_user_permissions(user)",
        "get_allowed_docs_for_doctype",
        "validate_company_access(company, \"Fleet Vehicle\")",
    ),
    "sotrama/permissions.py": (
        "get_single_value_with_tp_settings_field_permissions",
        "get_value_with_tp_settings_field_permissions",
        "isinstance(filters, dict) or filters",
        "validate_link_and_fetch_without_tp_settings_singleton",
        "get_list_with_tp_settings_permissions",
        "tp_company_defaults_query_conditions",
        "tp_settings_query_conditions",
        "prevent_unsafe_fleet_docsharing",
        "remove_unsafe_fleet_docshares",
        "SOTRAMA_CHILD_TABLE_DOCTYPES",
        "sotrama_child_table_query_conditions",
        "is_company_scoped_fleet_attachment",
        "is_direct_company_scoped_fleet_attachment",
        "prevent_fleet_attachment_content_reuse",
        "_prevent_cross_company_file_reuse",
        "_get_file_attachment_company",
        "FLEET_FILE_PRIVACY_FIELD",
        "_ensure_fleet_file_privacy_field",
        "_filter_fleet_attachment_metadata",
        "secure_company_scoped_fleet_attachment",
        "remove_unsafe_fleet_docshares_for_file",
        "COMPANY_SCOPED_FLEET_DOCTYPES",
        "ignore_share_permissions=True",
        "doc.get(\"everyone\")",
        "prevent_fleet_attachment_content_reuse(file_doc)",
        "title=\"Remote Fleet attachment detached\"",
        "title=\"Duplicate Fleet attachment detached\"",
        "secure_duplicate_fleet_file_rows(file_doc)",
        "_ensure_fleet_file_privacy_field()",
        "def file_has_permission",
        "def file_query_conditions",
        "def can_access_driver_private_attachment",
        "def can_access_company_scoped_fleet_attachment",
        "def _prevent_cross_company_file_reuse",
        "def _get_file_attachment_company",
        "def _can_read_driver_attachment_parent",
        "def _secure_duplicate_driver_file_rows",
        "def secure_duplicate_fleet_file_rows",
        "def _require_driver_private_file_write_access",
        "def _validate_driver_private_file_paths",
        "def _clear_attached_file_field",
        "def _remove_private_driver_file_shares",
        "def driver_compliance_record_query_conditions",
        "def remove_unsafe_fleet_docshares",
        "def enforce_fleet_company_user_permissions",
        "def remove_unsafe_fleet_docshares_for_user",
        "def remove_unsafe_fleet_docshares_for_document",
        "Driver compliance attachments cannot be shared directly.",
        "\"owner\"",
        "frappe.get_roles(share_owner)",
        "getdoc_with_driver_attachment_filter",
        "get_docinfo_with_driver_attachment_filter",
        "get_filtered_attachments_with_driver_attachment_filter",
        "def secure_driver_private_attachment",
        "def preserve_driver_file_privacy_on_uninstall",
        "def preserve_fleet_file_privacy_on_uninstall",
        "sotrama_private_driver_attachment",
        "Private Driver compliance attachment",
    ),
    "sotrama/setup/install.py": (
        "frappe.db.delete(\"Module Def\", {\"name\": module_name})",
    ),
    "sotrama/migrations/company.py": (
        "TRIM(COALESCE(`tax_id`, '')) = ''",
        "hide_managed_legacy_company_nif",
        "def migrate_legacy_company_nif",
        "_is_managed_company_field(legacy_field)",
        "if not standard_nif:",
    ),
    "sotrama/overrides/file.py": (
        "class DriverPrivateFileMixin",
        "def is_downloadable",
        "def before_insert(self)",
        "def after_insert(self)",
        "base_after_insert = getattr(super(), \"after_insert\", None)",
        "def on_update(self)",
        "FLEET_FILE_PRIVACY_FIELD",
        "secure_duplicate_fleet_file_rows",
        "self.is_private = 1",
        "result = super().before_insert()",
        "can_access_driver_private_attachment",
        "can_access_company_scoped_fleet_attachment",
    ),
    "sotrama/migrations/security.py": (
        "file_doc = frappe.get_doc(\"File\", row.name)",
        "file_doc.save(ignore_permissions=True)",
        "def migrate_driver_private_attachments",
        "def remediate_fleet_alert_todo_assignments",
    ),
    "sotrama/patches.txt": (
        "post_model_sync",
    ),
    "sotrama/setup/uninstall.py": (
        "preserve_driver_file_privacy_on_uninstall",
        "preserve_fleet_file_privacy_on_uninstall",
    ),
}

FORBIDDEN_FRAGMENTS: dict[str, tuple[str, ...]] = {
    "sotrama/public/js/job_card.js": (
        "frappe.db.get_value('Employee'",
        "frappe.db.get_value('Item'",
    ),
    "sotrama/tp/doctype/fleet_driver/fleet_driver.py": (
        "License Number is required",
    ),
    "sotrama/public/js/driver.js": (
        "phone: message.",
        "cell_number",
        "personal_email",
    ),
    "sotrama/hooks.py": (
        "def run_after_migrate",
    ),
    "sotrama/migrations/security.py": (
        "file_doc.handle_is_private_changed()",
        "frappe.db.set_value(\"File\", file_name, \"is_private\", 1)",
    ),
    "sotrama/tp/settings.py": (
        "frappe.get_list(\"Company\"",
    ),
}


class TestSourceContracts(unittest.TestCase):
    """Behavioural rules that a refactor must keep unless the rule itself changes."""

    def test_logistics_plan_conflicts_are_company_scoped_and_ignore_cancelled_rows(self):
        source = _source("sotrama/tp/doctype/fleet_logistics_plan/fleet_logistics_plan.py")
        for fragment in (
            "(plan.docstatus == 1)",
            "(plan.company == self.company)",
            '(allocation.status != "Cancelled")',
            '(allocation.parenttype == "Fleet Logistics Plan")',
            '(allocation.parentfield == "allocations")',
        ):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, source)

    def test_print_template_effective_date_is_enforced_before_display(self):
        source = _source("sotrama/sotrama/document_control.py")
        self.assertIn("metadata.effective_from", source)
        self.assertIn("getdate(metadata.effective_from) > getdate(today())", source)

    def test_required_source_fragments_are_present(self):
        for relative, fragments in SOURCE_FRAGMENTS.items():
            source = _source(relative)
            for fragment in fragments:
                with self.subTest(path=relative, fragment=fragment):
                    self.assertIn(fragment, source, f"{relative} no longer contains {fragment!r}")

    def test_forbidden_source_fragments_are_absent(self):
        for relative, fragments in FORBIDDEN_FRAGMENTS.items():
            source = _source(relative)
            for fragment in fragments:
                with self.subTest(path=relative, fragment=fragment):
                    self.assertNotIn(fragment, source, f"{relative} must not contain {fragment!r}")

    def test_controllers_validate_the_linked_document_they_expose(self):
        for relative in (
            "sotrama/tp/doctype/fleet_vehicle/fleet_vehicle.py",
            "sotrama/tp/doctype/vehicle_inspection/vehicle_inspection.py",
            "sotrama/tp/doctype/breakdown_incident/breakdown_incident.py",
            "sotrama/tp/doctype/operational_task/operational_task.py",
            "sotrama/tp/doctype/fleet_maintenance_plan/fleet_maintenance_plan.py",
            "sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.py",
        ):
            with self.subTest(path=relative):
                self.assertIn(
                    "validate_linked_document_read_permission",
                    _source(relative),
                    "Linked records must be readable by the acting user",
                )

    def test_submitted_company_immutability_is_one_shared_rule(self):
        """Both Fleet masters delegate the post-submission rule to one helper.

        The two DocTypes differ only in the guidance they show, so the
        condition itself must not be copy-pasted back into a controller.
        """
        for relative in (
            "sotrama/tp/doctype/fleet_vehicle/fleet_vehicle.py",
            "sotrama/tp/doctype/fleet_driver/fleet_driver.py",
        ):
            source = _source(relative)
            with self.subTest(path=relative):
                self.assertIn("prevent_submitted_company_change(", source)
                self.assertNotIn(
                    "previous.docstatus == 1",
                    source,
                    "The submitted-Company rule belongs in tp/validation.py",
                )

    def test_controllers_scope_the_company_they_accept(self):
        scopes = {
            "sotrama/tp/doctype/fleet_vehicle/fleet_vehicle.py": "Fleet Vehicle",
            "sotrama/tp/doctype/fleet_driver/fleet_driver.py": "Fleet Driver",
            "sotrama/tp/doctype/operational_task/operational_task.py": "Operational Task",
            "sotrama/tp/doctype/maintenance_job_card/maintenance_job_card.py": "Maintenance Job Card",
            "sotrama/tp/doctype/vehicle_inspection/vehicle_inspection.py": "Vehicle Inspection",
            "sotrama/tp/doctype/breakdown_incident/breakdown_incident.py": "Breakdown Incident",
            "sotrama/tp/doctype/fleet_maintenance_plan/fleet_maintenance_plan.py": "Fleet Maintenance Plan",
            "sotrama/tp/doctype/fleet_logistics_plan/fleet_logistics_plan.py": "Fleet Logistics Plan",
            "sotrama/tp/doctype/company_classification/company_classification.py": "Company Classification",
        }
        for relative, applicable_for in scopes.items():
            with self.subTest(path=relative):
                self.assertIn(f'validate_company_access(self.company, "{applicable_for}")', _source(relative))


class TestPermissionHooks(unittest.TestCase):
    def setUp(self):
        self.hooks = _hooks()

    def test_child_tables_are_only_queryable_through_their_parent(self):
        conditions = self.hooks["permission_query_conditions"]
        for doctype in (
            "Breakdown Photo",
            "Inspection Item",
            "Job Card Labour",
            "Job Card Other Cost",
            "Job Card Part",
            "Job Card Photo",
            "Vehicle Document",
        ):
            with self.subTest(doctype=doctype):
                self.assertEqual(
                    conditions[doctype], "sotrama.permissions.sotrama_child_table_query_conditions"
                )

    def test_fleet_doctypes_apply_company_user_permissions(self):
        hooks = self.hooks["has_permission"]
        doc_events = self.hooks["doc_events"]
        for doctype in (
            "Fleet Vehicle",
            "Fleet Driver",
            "Vehicle Inspection",
            "Breakdown Incident",
            "Operational Task",
            "Fleet Maintenance Plan",
            "Maintenance Job Card",
            "Company Classification",
        ):
            with self.subTest(doctype=doctype):
                self.assertEqual(hooks[doctype], "sotrama.permissions.enforce_fleet_company_user_permissions")
                self.assertTrue(doc_events.get(doctype), "Fleet DocTypes run their share cleanup hooks")


class TestQueryPaginationParameters(unittest.TestCase):
    """Queries use the pagination names Frappe 16 documents, not the retired aliases.

    frappe.model.qb_query.DatabaseQuery.execute() still maps ``limit_page_length``,
    ``limit_start``, ``start`` and ``page_length`` onto ``limit``/``offset`` while
    emitting a deprecation notice that removes them in v17
    (frappe/deprecation_dumpster.py). Sotrama supports ``frappe >= 16.63,<17``, so
    a query written against an alias breaks as soon as the site moves to v17.
    """

    DEPRECATED_PAGINATION_KEYWORDS = {
        "limit_page_length": "limit",
        "limit_start": "offset",
        "start": "offset",
        "page_length": "limit",
    }

    def test_queries_do_not_pass_pagination_aliases_frappe_retires_in_v17(self):
        offenders = []
        for path in sorted(PACKAGE.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                for keyword in node.keywords:
                    if keyword.arg not in self.DEPRECATED_PAGINATION_KEYWORDS:
                        continue
                    replacement = self.DEPRECATED_PAGINATION_KEYWORDS[keyword.arg]
                    offenders.append(
                        f"{path.relative_to(APP_ROOT)}:{keyword.value.lineno} "
                        f"{keyword.arg}= (use {replacement}=)"
                    )
        self.assertEqual(
            offenders,
            [],
            "Frappe 16 deprecates these pagination arguments and removes them in "
            "v17. Pass limit=/offset= instead:\n" + "\n".join(offenders),
        )


def _positional_argument_count(module: str, function: str) -> int:
    """Count positional parameters declared for a handler."""
    node = _resolve_function(module, function)
    if node is None:
        return -1
    return len(node.args.posonlyargs) + len(node.args.args)


if __name__ == "__main__":
    unittest.main()
