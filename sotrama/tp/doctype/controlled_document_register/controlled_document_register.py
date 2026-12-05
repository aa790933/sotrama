import frappe
from frappe import _
from frappe.model.document import Document


class ControlledDocumentRegister(Document):
    def validate(self):
        from sotrama.tp.settings import validate_company_access

        validate_company_access(self.company, "Controlled Document Register")
        previous = self.get_doc_before_save()
        if not previous:
            if self.status != "Draft":
                frappe.throw(_("A new controlled document must start in Draft status."))
            return

        if self.status != previous.status:
            frappe.throw(
                _("Status cannot be changed directly; configure an authorized approval workflow first.")
            )

        if previous.status == "Approved" and any(
            self.get(fieldname) != previous.get(fieldname)
            for fieldname in ("document_reference", "revision")
        ):
            frappe.throw(
                _("Document Reference and Revision are immutable after approval; create a new document revision.")
            )
