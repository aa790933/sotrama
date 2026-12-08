import frappe
from frappe import _
from frappe.model.document import Document


class EquipmentRegisterPrintout(Document):
    def validate(self):
        if not self.company:
            frappe.throw(_("Company is required."))
        from sotrama.tp.settings import validate_company_access

        validate_company_access(self.company, self.doctype)

