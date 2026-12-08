import frappe
from frappe import _
from frappe.model.document import Document


class RiskOpportunityRegisterPrintout(Document):
    def validate(self):
        if not self.company or not self.process_reference:
            frappe.throw(_("Company and Process are required."))
        from sotrama.tp.settings import validate_company_access

        validate_company_access(self.company, self.doctype)
        process = frappe.get_doc("Quality Procedure", self.process_reference)
        process.check_permission("read")
        process_company = process.get("sotrama_company")
        if process_company and process_company != self.company:
            frappe.throw(_("The selected Quality Procedure belongs to another Company."))

