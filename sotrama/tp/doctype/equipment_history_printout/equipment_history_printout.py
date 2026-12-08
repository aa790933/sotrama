import frappe
from frappe import _
from frappe.model.document import Document


class EquipmentHistoryPrintout(Document):
    def validate(self):
        if not self.vehicle:
            frappe.throw(_("Fleet Vehicle is required."))
        if self.from_date and self.to_date and self.to_date < self.from_date:
            frappe.throw(_("To Date cannot be before From Date."))
        from sotrama.tp.settings import validate_company_access

        vehicle = frappe.get_doc("Fleet Vehicle", self.vehicle)
        vehicle.check_permission("read")
        if self.company and self.company != vehicle.company:
            frappe.throw(_("The selected Fleet Vehicle belongs to another Company."))
        self.company = vehicle.company
        self.vehicle_reference = vehicle.license_plate
        self.vehicle_make = vehicle.vehicle_make
        self.vehicle_model = vehicle.model
        validate_company_access(self.company, self.doctype)

