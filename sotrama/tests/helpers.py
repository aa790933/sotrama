"""Shared helpers for Sotrama domain-focused Frappe tests."""

import inspect
import json
from pathlib import Path

import frappe


def _get_test_company():
    company = (
        frappe.db.get_single_value("TP Settings", "default_company")
        if frappe.db.exists("DocType", "TP Settings")
        else None
    )
    if not company or not frappe.db.exists("Company", company):
        company = frappe.db.get_value("Company", {}, "name")
    if not company:
        raise AssertionError(
            "The Sotrama test suite requires at least one ERPNext Company."
        )
    return company


def _sotrama_package_path():
    """Return the importable Sotrama package directory inside the app checkout."""
    return Path(frappe.get_app_path("sotrama"))


def _read_doctype_fields(doctype):
    """Return the `fields` list of a DocType's shipped JSON definition.

    Frappe copies a DocType into the database during migration, so a test that
    only reads `frappe.get_meta` cannot tell a field Sotrama declares from one a
    stale row still carries. Reading the JSON checks the shipped source directly.
    """
    path = _sotrama_package_path() / "tp" / "doctype" / doctype / f"{doctype}.json"
    return json.loads(path.read_text(encoding="utf-8"))["fields"]


def _call_controller_method(controller, method_name, data):
    """Call a one-argument controller method with `data` standing in for `self`.

    Frappe resolves controller methods on the type, so tests may pass a plain
    `frappe._dict` of fields instead of a saved Document. That only works if
    sibling helper methods stay reachable: `frappe._dict` maps a missing
    attribute to `None` (`__getattr__ = dict.get`), so a bare
    `self._other_method(...)` returns `None` and then fails with
    "'NoneType' object is not callable" - a harness artefact, not app behaviour.

    Bind the controller's own methods onto `data` for the duration of the call
    so the method body runs exactly as it would on a real instance. A real
    Document already resolves them through its class, so it is called as is.
    Names the data already defines are never rebound, so a stub always wins, and
    every temporary key is removed again, even when the method raises.
    """
    method = inspect.getattr_static(controller, method_name)
    if isinstance(data, controller):
        return method(data)

    bindings = {
        name: attribute.__get__(data, type(data))
        for name, attribute in inspect.getmembers_static(controller)
        if not name.startswith("__")
        and callable(attribute)
        and not isinstance(attribute, type)
        and name not in data
    }

    data.update(bindings)
    try:
        return method(data)
    finally:
        for name in bindings:
            data.pop(name, None)
