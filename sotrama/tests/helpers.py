"""Shared helpers for Sotrama domain-focused Frappe tests."""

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


def _call_controller_method(controller, method_name, document):
    """Evaluate a one-argument controller method the way the framework does.

    A Frappe controller method is written as an unbound `def m(self, ...)`. Tests
    that call it as `Controller.m(data)` bind `data` to `self`, so `self` is not a
    document and `self._other_method()` returns `None` and then fails. Calling it
    on an instance keeps `self` a document and returns the method's real result.
    """
    return getattr(document, method_name)()


