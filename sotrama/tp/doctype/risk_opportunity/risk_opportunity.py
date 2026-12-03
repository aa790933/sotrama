import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, today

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
    Manages risks and opportunities per E.MNG.11 with workflow-driven lifecycle.
    """

    def validate(self):
        self._validate_dates()
        self._set_company()
        self._validate_company_access()
        self._validate_responsible()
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

    def _validate_status_transition(self):
        """Enforce the E.MNG.11 status model.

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