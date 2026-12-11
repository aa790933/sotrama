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


def _call_controller_method(controller, method_name, *args):
    """Evaluate a controller method the way the framework does at runtime.

    A Frappe controller method is written as an unbound `def m(self, ...)`. Tests
    that call it as `Controller.m(data)` therefore bind `data` to `self`, which
    only works once the body happens to dereference `self`; the same line then
    evaluates to `None` and later `self.<field>` reads fail. Pass the wrapped
    document as `self` whenever the function is unbound, and call real bound
    methods (which already carry their instance) as they are.
    """
    method = getattr(controller, method_name)
    if inspect.isfunction(method):
        document, *rest = args
        return method(document, *rest)
    return method(*args)


