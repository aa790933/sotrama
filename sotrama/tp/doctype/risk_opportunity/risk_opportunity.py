import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, today

from sotrama.tp.validation import validate_linked_document_read_permission

RISK_OPPORTUNITY_STATUS_TRANSITIONS = {
    "Draft": {"Under Review"},
    "Under Review": {"Approved", "Draft"},
    "Approved": {"In Progress", "Under Review"},
    "In Progress": {"Closed", "Approved"},
    "Closed": set(),
}


class RiskOpportunity(Document):
    """
    ISO 9001:2015 Risk & Opportunity Register — Clause 6.1
    Manages company-scoped risks and opportunities with a workflow-driven lifecycle.
    """

    def validate(self):
        self._validate_dates()
        self._set_company()
        self._validate_company_access()
        self._validate_responsible()
        self._validate_process_reference()
        self._validate_risk_assessment()
        self._validate_status_transition()

    def _validate_dates(self):
        """Validate date fields."""
        if self.deadline and getdate(self.deadline) < getdate(today()):
            # Warn but don't block — overdue risks still need to be recorded
            frappe.msgprint(
                _("Deadline is in the past. Please review urgency."),
                alert=True,
                indicator="orange"
            )

    def _set_company(self):
        """Set company from TP Settings or user default if not set."""
        if not self.company:
            from sotrama.tp.settings import get_tp_setting
            self.company = get_tp_setting("default_company") or frappe.defaults.get_user_default("Company")

    def _validate_company_access(self):
        """Ensure user has access to the document's company."""
        if self.company:
            from sotrama.tp.settings import validate_company_access
            validate_company_access(self.company, "Risk Opportunity")

    def _validate_responsible(self):
        """Validate responsible role is from allowed options."""
        # Derive allowed roles from DocType field options to avoid duplication
        meta = frappe.get_meta(self.doctype)
        field = meta.get_field("responsible")
        allowed_roles = [opt for opt in (field.options or "").split("\n") if opt] if field else []
        if self.responsible and self.responsible not in allowed_roles:
            frappe.throw(_("Invalid responsible role: {0}").format(self.responsible))

    def _validate_process_reference(self):
        if self.process_reference:
            process_row = frappe.db.get_value(
                "Quality Procedure Process",
                self.process_reference,
                ["parent", "parenttype"],
                as_dict=True,
            )
            if not process_row or process_row.parenttype != "Quality Procedure":
                frappe.throw(_("The selected Process Step is unavailable."))
            validate_linked_document_read_permission(
                "Quality Procedure", process_row.parent
            )
            process_company = frappe.db.get_value(
                "Quality Procedure", process_row.parent, "sotrama_company"
            )
            if process_company and process_company != self.company:
                frappe.throw(
                    _("The selected Quality Procedure belongs to another Company.")
                )

    def _validate_risk_assessment(self):
        probability = self._rating_value(self.probability)
        impact = self._rating_value(self.impact)
        self.inherent_risk_score = probability * impact if probability and impact else None

        residual_probability = self._rating_value(self.residual_probability)
        residual_impact = self._rating_value(self.residual_impact)
        if bool(residual_probability) != bool(residual_impact):
            frappe.throw(
                _("Residual Probability and Residual Impact must be completed together.")
            )
        self.residual_risk_score = (
            residual_probability * residual_impact
            if residual_probability and residual_impact
            else None
        )

        if self.status == "Closed":
            if not self.residual_risk_score:
                frappe.throw(
                    _("Complete the residual risk assessment before closing this record.")
                )
            if self.action_effectiveness in (None, "", "Not Assessed"):
                frappe.throw(
                    _("Assess action effectiveness before closing this record.")
                )
            if not self.review_date:
                frappe.throw(_("Review Date is required before closing this record."))

    @staticmethod
    def _rating_value(value):
        if not value:
            return None
        try:
            rating = int(str(value).split("-", 1)[0].strip())
        except (TypeError, ValueError):
            frappe.throw(_("Risk ratings must use the configured 1-to-5 scale."))
        if rating < 1 or rating > 5:
            frappe.throw(_("Risk ratings must use the configured 1-to-5 scale."))
        return rating

    def _validate_status_transition(self):
        """Enforce the risk and opportunity status model.

        The Risk Opportunity Workflow applies the same transitions and additionally
        checks the acting user's role, so this guard only rejects direct field edits
        that skip the workflow.
        """
        previous = self.get_doc_before_save()
        if previous is None:
            if self.status not in (None, "", "Draft"):
                frappe.throw(_("A new Risk Opportunity must start in Draft status."))
            return

        if previous.status == self.status:
            return

        if self.status not in RISK_OPPORTUNITY_STATUS_TRANSITIONS.get(previous.status, set()):
            frappe.throw(
                _("Status cannot change from {0} to {1}.").format(
                    previous.status, self.status
                )
            )

    def on_submit(self):
        """Hook for future notifications or integrations."""

    def on_cancel(self):
        """Hook for future cleanup on cancellation."""
