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
        self._validate_system_managed_fields()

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
        """Enforce server-side status transitions per RISK_OPPORTUNITY_STATUS_TRANSITIONS."""
        previous = self.get_doc_before_save()
        if self.docstatus == 0 and self.status != "Draft":
            frappe.throw(_("A new Risk Opportunity must start in Draft status."))
        if not previous or previous.docstatus != 1 or previous.status == self.status:
            return
        if self.status not in RISK_OPPORTUNITY_STATUS_TRANSITIONS.get(previous.status, set()):
            frappe.throw(
                _("Status cannot change from {0} to {1}.").format(
                    previous.status, self.status
                )
            )

    def _validate_system_managed_fields(self):
        """Protect fields managed by workflow."""
        system_fields = ("status",)
        previous = self.get_doc_before_save()
        if not previous:
            if any(self.get(fieldname) for fieldname in system_fields if self.get(fieldname) != "Draft"):
                frappe.throw(_("Status is managed by the workflow."))
            return

        for fieldname in system_fields:
            current_value = self.get(fieldname)
            previous_value = previous.get(fieldname)
            if current_value != previous_value:
                frappe.throw(
                    _("{0} is managed by the workflow.").format(
                        frappe.get_meta(self.doctype).get_label(fieldname)
                    )
                )

    def on_submit(self):
        """Hook for future notifications or integrations."""
        pass

    def on_cancel(self):
        """Hook for future cleanup on cancellation."""
        pass