from collections import defaultdict

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate


class ToolCustodyVoucher(Document):
    def validate(self):
        self._validate_company_and_project()
        self._validate_issue_entry()
        self._validate_return_entry()
        if self.docstatus == 0:
            self.status = "Draft"
        elif self.docstatus == 1:
            self.status = self._get_return_status()

    def before_submit(self):
        self._validate_issue_entry()
        if self.return_stock_entry:
            frappe.throw(_("Record the return only after the custody voucher has been issued."))
        self.status = "Issued"

    def before_update_after_submit(self):
        previous = self.get_doc_before_save()
        if not previous:
            return
        immutable = ("company", "project", "issue_date", "stock_entry", "custodian_name", "custodian_function")
        for fieldname in immutable:
            if self.get(fieldname) != previous.get(fieldname):
                frappe.throw(_("{0} cannot be changed after the custody voucher is issued.").format(
                    frappe.get_meta(self.doctype).get_label(fieldname)
                ))

    def before_cancel(self):
        for fieldname in ("stock_entry", "return_stock_entry"):
            entry_name = self.get(fieldname)
            if entry_name and frappe.db.get_value("Stock Entry", entry_name, "docstatus") == 1:
                frappe.throw(_("Cancel linked Stock Entry {0} before cancelling this custody voucher.").format(entry_name))

    def on_cancel(self):
        self.db_set("status", "Cancelled", update_modified=False)

    def _validate_company_and_project(self):
        if not self.company:
            frappe.throw(_("Company is required."))
        from sotrama.tp.settings import validate_company_access

        validate_company_access(self.company, self.doctype)
        if self.project:
            from sotrama.tp.validation import validate_linked_document_read_permission

            validate_linked_document_read_permission("Project", self.project)
            project_company = frappe.db.get_value("Project", self.project, "company")
            if project_company and project_company != self.company:
                frappe.throw(_("The selected Project belongs to another Company."))

    def _get_stock_entry(self, fieldname: str):
        name = self.get(fieldname)
        if not name:
            return None
        frappe.has_permission("Stock Entry", "read", doc=name, throw=True)
        entry = frappe.get_doc("Stock Entry", name)
        if entry.docstatus != 1 or entry.purpose != "Material Transfer" or entry.company != self.company:
            frappe.throw(_("{0} must be a submitted Material Transfer for this Company.").format(
                frappe.get_meta(self.doctype).get_label(fieldname)
            ))
        if not entry.from_warehouse or not entry.to_warehouse:
            frappe.throw(_("The linked Material Transfer must have both source and target warehouses."))
        return entry

    def _validate_issue_entry(self):
        if not self.stock_entry:
            if self.docstatus == 0:
                return
            frappe.throw(_("Issue Stock Entry is required before submitting the custody voucher."))
        issue = self._get_stock_entry("stock_entry")
        if issue:
            if self.project and issue.project and issue.project != self.project:
                frappe.throw(_("The Issue Stock Entry belongs to another Project."))
            if self.issue_date and getdate(self.issue_date) != getdate(issue.posting_date):
                frappe.throw(_("Date must match the Issue Stock Entry posting date."))
            self.issue_date = issue.posting_date
            duplicate = frappe.db.exists(
                "Tool Custody Voucher",
                {"stock_entry": issue.name, "name": ["!=", self.name or ""], "docstatus": ["!=", 2]},
            )
            if duplicate:
                frappe.throw(_("Stock Entry {0} is already linked to custody voucher {1}.").format(issue.name, duplicate))

    def _validate_return_entry(self):
        if not self.return_stock_entry:
            if self.return_date or self.returned_by or self.returned_function:
                frappe.throw(_("Return date and remettant details require a linked Return Stock Entry."))
            return
        if self.docstatus != 1:
            frappe.throw(_("A return can be recorded only after the custody voucher is submitted."))
        if not self.return_date or not self.returned_by or not self.returned_function:
            frappe.throw(_("Return date, remettant name and function are required."))

        issue = self._get_stock_entry("stock_entry")
        returned = self._get_stock_entry("return_stock_entry")
        if getdate(self.return_date) != getdate(returned.posting_date):
            frappe.throw(_("Return Date must match the Return Stock Entry posting date."))
        if returned.from_warehouse != issue.to_warehouse or returned.to_warehouse != issue.from_warehouse:
            frappe.throw(_("The Return Stock Entry must transfer stock from the custody warehouse back to the original warehouse."))
        if self.project and returned.project and returned.project != self.project:
            frappe.throw(_("The Return Stock Entry belongs to another Project."))

        issued_qty = defaultdict(float)
        returned_qty = defaultdict(float)
        for row in issue.items:
            key = (row.item_code, row.uom)
            issued_qty[key] += flt(row.transfer_qty)
        for row in returned.items:
            key = (row.item_code, row.uom)
            if key not in issued_qty:
                frappe.throw(_("Return item {0} was not part of the original issue.").format(row.item_code))
            returned_qty[key] += flt(row.transfer_qty)
            if returned_qty[key] > issued_qty[key] + 1e-9:
                frappe.throw(_("Returned quantity for Item {0} exceeds the issued quantity.").format(row.item_code))

        duplicate = frappe.db.exists(
            "Tool Custody Voucher",
            {"return_stock_entry": returned.name, "name": ["!=", self.name or ""], "docstatus": ["!=", 2]},
        )
        if duplicate:
            frappe.throw(_("Return Stock Entry {0} is already linked to custody voucher {1}.").format(returned.name, duplicate))

    def _get_return_status(self):
        if not self.return_stock_entry:
            return "Issued"
        issue = self._get_stock_entry("stock_entry")
        returned = self._get_stock_entry("return_stock_entry")
        issued_qty = defaultdict(float)
        returned_qty = defaultdict(float)
        for row in issue.items:
            issued_qty[(row.item_code, row.uom)] += flt(row.transfer_qty)
        for row in returned.items:
            returned_qty[(row.item_code, row.uom)] += flt(row.transfer_qty)
        return "Returned" if all(returned_qty[key] >= qty - 1e-9 for key, qty in issued_qty.items()) else "Partially Returned"
