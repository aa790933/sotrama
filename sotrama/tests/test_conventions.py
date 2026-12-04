"""Static conformance checks for Sotrama metadata and Frappe hook contracts.

These checks only read the repository, so they run in the fast static CI job
without a site or a database. Each rule mirrors how Frappe itself consumes the
record: ``DocType`` fields are read by ``frappe.model.meta`` and the hooks are
resolved by ``frappe.get_attr`` when the app is loaded.
"""

from __future__ import annotations

import ast
import json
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
    def test_text_sources_are_utf8_without_bom(self):
        suffixes = {".py", ".js", ".json", ".po", ".pot", ".md", ".txt", ".html", ".css"}
        for path in PACKAGE.rglob("*"):
            if path.suffix not in suffixes or not path.is_file():
                continue
            raw = path.read_bytes()
            with self.subTest(path=path.relative_to(APP_ROOT).as_posix()):
                self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "file starts with a UTF-8 BOM")
                raw.decode("utf-8")


def _positional_argument_count(module: str, function: str) -> int:
    """Count positional parameters declared for a handler."""
    node = _resolve_function(module, function)
    if node is None:
        return -1
    return len(node.args.posonlyargs) + len(node.args.args)


if __name__ == "__main__":
    unittest.main()
