"""Shared helpers for Sotrama domain-focused Frappe tests."""

import inspect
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


def _call_controller_method(controller, method_name, data):
    """Call a one-argument controller method with `data` standing in for `self`.

    Frappe resolves controller methods on the type, so tests must not rely on
    `data` being a Document. A `frappe._dict` in particular maps a missing
    attribute to `None` (`__getattr__ = dict.get`), so `self._other_method()`
    silently returns None and then fails. Call the underlying function directly,
    which also matches how the framework invokes the method, and never triggers
    attribute lookups on `data`.
    """
    return inspect.getattr_static(controller, method_name)(data)


