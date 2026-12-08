import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime


class InternalMaterialRequest(Document):
    def validate(self):
        self._validate_company_and_material_request()

    def after_insert(self):
        self._link_material_request()

    def before_submit(self):
        if self.workflow_state != "Approved":
            frappe.throw(_("An Internal Material Request can be submitted only after General Manager approval."))
        self._validate_company_and_material_request()
        material_request = frappe.get_doc("Material Request", self.material_request)
        if material_request.docstatus != 0:
            frappe.throw(_("The linked Material Request must still be in Draft before final approval."))
        frappe.has_permission("Material Request", "submit", doc=material_request, throw=True)

    def on_submit(self):
        material_request = frappe.get_doc("Material Request", self.material_request)
        material_request.check_permission("submit")
        if material_request.docstatus != 0:
            frappe.throw(_("The linked Material Request is no longer in Draft."))
        material_request.submit()

    def before_cancel(self):
        material_request = frappe.get_doc("Material Request", self.material_request)
        material_request.check_permission("read")
        if material_request.docstatus == 1:
            frappe.throw(_("Cancel the linked ERPNext Material Request before cancelling this approval cover sheet."))

    def _validate_company_and_material_request(self):
        if not self.material_request:
            frappe.throw(_("ERPNext Material Request is required."))
        from sotrama.tp.settings import validate_company_access

        material_request = frappe.get_doc("Material Request", self.material_request)
        material_request.check_permission("read")
        if self.company and self.company != material_request.company:
            frappe.throw(_("The Internal Material Request and ERPNext Material Request must belong to the same Company."))
        self.company = material_request.company
        validate_company_access(self.company, self.doctype)
        if material_request.docstatus != 0:
            frappe.throw(_("Create the Internal Material Request before submitting the linked ERPNext Material Request."))
        linked = material_request.get("sotrama_internal_request")
        if linked and linked != self.name:
            frappe.throw(_("This ERPNext Material Request is already linked to Internal Material Request {0}.").format(linked))
        if self.request_type == "Other" and not (self.request_type_other or "").strip():
            frappe.throw(_("Specify the nature of need when Other is selected."))

    def _link_material_request(self):
        material_request = frappe.get_doc("Material Request", self.material_request)
        material_request.check_permission("write")
        if material_request.get("sotrama_internal_request") not in (None, "", self.name):
            frappe.throw(_("The ERPNext Material Request is already linked to another approval cover sheet."))
        if not material_request.get("sotrama_internal_request"):
            material_request.sotrama_internal_request = self.name
            material_request.save()


def validate_internal_material_request_workflow(doc, method=None):
    """Stamp the acting approver and enforce the assigned-user approval chain."""
    previous = doc.get_doc_before_save()
    old_state = (previous.workflow_state or "Draft") if previous else "Draft"
    new_state = doc.workflow_state or "Draft"
    if old_state == new_state:
        return

    user = frappe.session.user
    if previous and old_state not in {"Draft", "Rejected"}:
        immutable = (
            "company",
            "material_request",
            "request_type",
            "request_type_other",
            "request_purpose",
            "requester_name",
            "requester_function",
            "hierarchical_approver",
            "processing_approver",
            "general_manager_approver",
        )
        for fieldname in immutable:
            if doc.get(fieldname) != previous.get(fieldname):
                frappe.throw(_("{0} cannot be changed after the request enters approval.").format(
                    frappe.get_meta(doc.doctype).get_label(fieldname)
                ))

    role_for_state = {
        "Pending Processing": ("hierarchical_approver", "hierarchical_approval_by", "hierarchical_approval_at"),
        "Pending General Manager Approval": ("processing_approver", "processing_by", "processing_at"),
        "Approved": ("general_manager_approver", "general_manager_by", "general_manager_at"),
    }
    if new_state == "Pending Hierarchical Approval":
        if not all(
            (doc.get(fieldname) or "").strip()
            for fieldname in ("requester_name", "requester_function", "request_purpose")
        ):
            frappe.throw(_("Requester Name, Requester Function and Purpose are required before submission."))
        if not all(doc.get(fieldname) for fieldname in (
            "hierarchical_approver", "processing_approver", "general_manager_approver"
        )):
            frappe.throw(_("Assign all three approvers before submitting the request."))
        assigned_roles = {
            "hierarchical_approver": "Sotrama Hierarchical Approver",
            "processing_approver": "Sotrama Request Processor",
            "general_manager_approver": "Sotrama General Manager",
        }
        for fieldname, role in assigned_roles.items():
            assigned_user = doc.get(fieldname)
            if not frappe.db.get_value("User", assigned_user, "enabled"):
                frappe.throw(_("The assigned approver {0} is disabled or unavailable.").format(assigned_user))
            if role not in frappe.get_roles(assigned_user):
                frappe.throw(_("User {0} must have the {1} role.").format(assigned_user, role))
        for fieldname in (
            "hierarchical_approval_by",
            "hierarchical_approval_at",
            "processing_by",
            "processing_at",
            "general_manager_by",
            "general_manager_at",
        ):
            doc.set(fieldname, None)
        for fieldname in (
            "hierarchical_comment",
            "processing_opinion",
            "processing_method",
            "processing_reference",
            "processing_comment",
            "general_manager_comment",
        ):
            doc.set(fieldname, None)
        doc.rejection_reason = None
        doc.rejected_by = None
        doc.rejected_at = None
        return

    if new_state in role_for_state:
        expected_field, by_field, at_field = role_for_state[new_state]
        if doc.get(expected_field) != user:
            frappe.throw(_("Only the assigned approver can perform this workflow action."))
        if new_state == "Pending General Manager Approval" and (
            doc.processing_opinion != "Favorable" or not doc.processing_method
        ):
            frappe.throw(
                _(
                    "A favorable processing opinion and processing method are required "
                    "before General Manager review."
                )
            )
        doc.set(by_field, user)
        doc.set(at_field, now_datetime())
        return

    if new_state == "Rejected":
        expected_by_state = {
            "Pending Hierarchical Approval": "hierarchical_approver",
            "Pending Processing": "processing_approver",
            "Pending General Manager Approval": "general_manager_approver",
        }
        expected_field = expected_by_state.get(old_state)
        if not expected_field or doc.get(expected_field) != user:
            frappe.throw(_("Only the assigned approver for the current stage can reject this request."))
        if not (doc.rejection_reason or "").strip():
            frappe.throw(_("Enter a reason before rejecting the request."))
        doc.rejected_by = user
        doc.rejected_at = now_datetime()
        return

    if old_state == "Rejected" and new_state == "Draft" and doc.owner != user:
        frappe.throw(_("Only the original requester can revise a rejected request."))



def validate_linked_material_request_submission(doc, method=None):
    """Keep the standard Material Request draft until its Sotrama approval is complete."""
    cover_name = doc.get("sotrama_internal_request")
    if not cover_name:
        return
    cover = frappe.get_doc("Internal Material Request", cover_name)
    if cover.material_request != doc.name or cover.company != doc.company:
        frappe.throw(_("The linked Internal Material Request does not match this ERPNext Material Request."))
    if cover.docstatus != 1 or cover.workflow_state != "Approved":
        frappe.throw(_("The Internal Material Request must complete all approvals before the Material Request can be submitted."))
