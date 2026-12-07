from contextlib import contextmanager
from unittest.mock import patch

import frappe
from frappe.model.workflow import apply_workflow
from frappe.tests import IntegrationTestCase

from sotrama.tests.helpers import _get_test_company


class TestRiskOpportunity(IntegrationTestCase):
	"""Test Risk Opportunity DocType, Workflow, and Permissions."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _get_test_company()

	def setUp(self):
		"""Create test dependencies."""
		self.company = self.__class__.company

	def test_create_risk_draft(self):
		"""Test creating a risk in Draft state with company scoping."""
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_type": "Risk",
			"probability": "3 - Possible",
			"impact": "3 - Moderate",
			"residual_probability": "3 - Possible",
			"residual_impact": "3 - Moderate",
			"risk_description": "Test risk: Equipment failure",
			"evaluation": "Important",
			"action_plan": "Implement preventive maintenance",
			"deadline": "2026-12-31",
			"responsible": "Maintenance Manager",
			"evidence_record": "Maintenance logs",
			"company": self.company,
		})
		risk.insert(ignore_permissions=True)

		self.assertEqual(risk.status, "Draft")
		self.assertEqual(risk.company, self.company)
		self.assertTrue(risk.name.startswith("RISK-"))

	def test_risk_requires_description_and_evaluation(self):
		"""Test that risk_description and evaluation are required."""
		# Missing risk_description
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_type": "Risk",
			"probability": "3 - Possible",
			"impact": "3 - Moderate",
			"evaluation": "Critical",
			"company": self.company,
		})
		with self.assertRaises(frappe.ValidationError):
			risk.insert(ignore_permissions=True)

		# Missing evaluation
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_type": "Risk",
			"probability": "3 - Possible",
			"impact": "3 - Moderate",
			"risk_description": "Test risk",
			"company": self.company,
		})
		with self.assertRaises(frappe.ValidationError):
			risk.insert(ignore_permissions=True)

	def test_invalid_responsible_role_rejected(self):
		"""Test that invalid responsible role is rejected."""
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_type": "Risk",
			"probability": "3 - Possible",
			"impact": "3 - Moderate",
			"risk_description": "Test risk",
			"evaluation": "Moderate",
			"responsible": "Invalid Role",
			"company": self.company,
		})
		with self.assertRaises(frappe.ValidationError):
			risk.insert(ignore_permissions=True)

	def test_valid_responsible_roles_accepted(self):
		"""Test that all configured responsible roles are accepted."""
		valid_roles = [
			"Maintenance Manager",
			"Fleet Manager",
			"Procurement Manager",
			"HR Manager",
			"Maintenance Manager & Fleet Manager",
			"All Managers",
		]

		for role in valid_roles:
			risk = frappe.get_doc({
				"doctype": "Risk Opportunity",
				"risk_type": "Risk",
				"probability": "3 - Possible",
				"impact": "3 - Moderate",
				"risk_description": f"Test risk for {role}",
				"evaluation": "Important",
				"responsible": role,
				"company": self.company,
			})
			risk.insert(ignore_permissions=True)
			self.assertEqual(risk.responsible, role)

	def test_status_protected_by_workflow(self):
		"""Test that status field cannot be changed directly (system managed)."""
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_type": "Risk",
			"probability": "3 - Possible",
			"impact": "3 - Moderate",
			"risk_description": "Test risk",
			"evaluation": "Critical",
			"company": self.company,
		})
		risk.insert(ignore_permissions=True)

		# Attempt to change status directly should fail
		risk.status = "Approved"
		with self.assertRaises(frappe.ValidationError):
			risk.save(ignore_permissions=True)

	def test_company_scoping_enforced(self):
		"""Test that the controller rejects a Company the user cannot access."""
		from sotrama.tp.doctype.risk_opportunity.risk_opportunity import RiskOpportunity

		# Create a minimal document instance for testing
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Test risk",
			"evaluation": "Critical",
			"company": "NON_EXISTENT_COMPANY",
		})

		with self.assertRaises(frappe.PermissionError):
			RiskOpportunity._validate_company_access(risk)

	def test_company_access_check_delegates_to_tp_settings(self):
		"""Test that the Company field is validated through TP Settings."""
		from sotrama.tp.doctype.risk_opportunity.risk_opportunity import RiskOpportunity

		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Test risk",
			"evaluation": "Critical",
			"company": self.company,
		})

		with patch("sotrama.tp.settings.validate_company_access") as mock_validate:
			RiskOpportunity._validate_company_access(risk)

		mock_validate.assert_called_once_with(self.company, "Risk Opportunity")

	def test_past_deadline_shows_warning(self):
		"""Test that past deadline shows warning but doesn't block."""
		with patch("frappe.msgprint") as mock_msgprint:
			risk = frappe.get_doc({
				"doctype": "Risk Opportunity",
				"risk_type": "Risk",
				"probability": "3 - Possible",
				"impact": "3 - Moderate",
				"risk_description": "Overdue risk",
				"evaluation": "Critical",
				"deadline": "2020-01-01",  # Past date
				"company": self.company,
			})
			# Should not raise, just show msgprint
			risk.insert(ignore_permissions=True)
			self.assertEqual(risk.status, "Draft")

			# Verify warning message was shown
			warnings = [
				call
				for call in mock_msgprint.call_args_list
				if "Deadline is in the past" in str(call.args[0])
			]
			self.assertEqual(len(warnings), 1)
			self.assertEqual(warnings[0].kwargs["indicator"], "orange")

	def test_inherent_and_residual_risk_scores_are_calculated(self):
		risk = frappe.get_doc(
			{
				"doctype": "Risk Opportunity",
				"company": self.company,
				"risk_type": "Risk",
				"risk_description": "Hydraulic system failure",
				"evaluation": "Important",
				"probability": "4 - Likely",
				"impact": "5 - Severe",
				"responsible": "Maintenance Manager",
			}
		).insert(ignore_permissions=True)

		self.assertEqual(risk.inherent_risk_score, 20)

		risk.residual_probability = "2 - Unlikely"
		risk.residual_impact = "3 - Moderate"
		risk.action_effectiveness = "Effective"
		risk.review_date = frappe.utils.today()
		risk.save(ignore_permissions=True)
		self.assertEqual(risk.residual_risk_score, 6)

	def test_residual_probability_and_impact_must_be_completed_together(self):
		risk = frappe.get_doc(
			{
				"doctype": "Risk Opportunity",
				"company": self.company,
				"risk_type": "Risk",
				"risk_description": "Hydraulic system failure",
				"evaluation": "Important",
				"probability": "4 - Likely",
				"impact": "5 - Severe",
				"residual_probability": "2 - Unlikely",
			}
		)
		with self.assertRaisesRegex(
			frappe.ValidationError,
			"Residual Probability and Residual Impact must be completed together",
		):
			risk.insert(ignore_permissions=True)


class TestRiskOpportunityWorkflow(IntegrationTestCase):
	"""Test Risk Opportunity Workflow transitions through Frappe's workflow engine."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = _get_test_company()

		# Create test users for different roles
		cls.fleet_manager = cls._create_test_user("fleet_manager", "Fleet Manager")
		cls.hr_manager = cls._create_test_user("hr_manager", "HR Manager")
		cls.workshop_user = cls._create_test_user("workshop_user", "Workshop")

	@classmethod
	def _create_test_user(cls, username, role):
		"""Create a test user with specific role."""
		email = f"{username}@test.example.com"
		if frappe.db.exists("User", email):
			user = frappe.get_doc("User", email)
		else:
			user = frappe.get_doc({
				"doctype": "User",
				"email": email,
				"first_name": username.replace("_", " ").title(),
				"send_welcome_email": 0,
			}).insert(ignore_permissions=True)

		if role not in frappe.get_roles(user.name):
			user.add_roles(role)

		return user.name

	def setUp(self):
		self.company = self.__class__.company
		self.fleet_manager = self.__class__.fleet_manager
		self.hr_manager = self.__class__.hr_manager
		self.workshop_user = self.__class__.workshop_user
		frappe.set_user("Administrator")
		# Never leak an impersonated session user into later test modules.
		self.addCleanup(frappe.set_user, "Administrator")

	@contextmanager
	def _acting_as(self, user):
		"""Apply a workflow action as `user` and always restore the session user."""
		previous_user = frappe.session.user
		frappe.set_user(user)
		try:
			yield
		finally:
			frappe.set_user(previous_user)

	def _create_risk(self):
		"""Create a risk in Draft state."""
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_type": "Risk",
			"probability": "3 - Possible",
			"impact": "3 - Moderate",
			"risk_description": "Workflow test risk",
			"evaluation": "Important",
			"action_plan": "Test action plan",
			"deadline": "2026-12-31",
			"responsible": "Maintenance Manager",
			"evidence_record": "Test evidence",
			"company": self.company,
		})
		risk.insert(ignore_permissions=True)
		return risk

	def _apply_workflow(self, risk, action):
		"""Apply a workflow action the same way Desk does."""
		return apply_workflow({"doctype": "Risk Opportunity", "name": risk.name}, action)

	def _status(self, risk):
		return frappe.db.get_value("Risk Opportunity", risk.name, "status")

	def _docstatus(self, risk):
		return frappe.db.get_value("Risk Opportunity", risk.name, "docstatus")

	def _submitted_risk(self):
		risk = self._create_risk()
		self._apply_workflow(risk, "Submit for Review")
		return risk

	def _approved_risk(self):
		risk = self._submitted_risk()
		self._apply_workflow(risk, "Approve")
		return risk

	def _in_progress_risk(self, assess_residual=True):
		risk = self._approved_risk()
		self._apply_workflow(risk, "Start Action")
		if assess_residual:
			risk.reload()
			risk.residual_probability = "2 - Unlikely"
			risk.residual_impact = "3 - Moderate"
			risk.action_effectiveness = "Effective"
			risk.review_date = frappe.utils.today()
			risk.save(ignore_permissions=True)
		return risk

	def test_workflow_submit_for_review_fleet_manager(self):
		"""Test Fleet Manager can submit for review (Draft -> Under Review)."""
		risk = self._create_risk()

		with self._acting_as(self.fleet_manager):
			self._apply_workflow(risk, "Submit for Review")

		self.assertEqual(self._status(risk), "Under Review")

	def test_workflow_submit_for_review_denied_for_workshop(self):
		"""Test Workshop cannot submit for review."""
		risk = self._create_risk()

		with self._acting_as(self.workshop_user), self.assertRaises(
			frappe.ValidationError
		):
			self._apply_workflow(risk, "Submit for Review")

		self.assertEqual(self._status(risk), "Draft")

	def test_workflow_approve_fleet_manager(self):
		"""Test Fleet Manager can approve (Under Review -> Approved)."""
		risk = self._submitted_risk()

		with self._acting_as(self.fleet_manager):
			self._apply_workflow(risk, "Approve")

		self.assertEqual(self._status(risk), "Approved")

	def test_workflow_approve_hr_manager(self):
		"""Test HR Manager can approve (Under Review -> Approved)."""
		risk = self._submitted_risk()

		with self._acting_as(self.hr_manager):
			self._apply_workflow(risk, "Approve")

		self.assertEqual(self._status(risk), "Approved")

	def test_workflow_approve_denied_for_workshop(self):
		"""Test Workshop cannot approve."""
		risk = self._submitted_risk()

		with self._acting_as(self.workshop_user), self.assertRaises(
			frappe.ValidationError
		):
			self._apply_workflow(risk, "Approve")

		self.assertEqual(self._status(risk), "Under Review")

	def test_workflow_start_action_workshop(self):
		"""Test Workshop can start action (Approved -> In Progress)."""
		risk = self._approved_risk()

		with self._acting_as(self.workshop_user):
			self._apply_workflow(risk, "Start Action")

		self.assertEqual(self._status(risk), "In Progress")

	def test_workflow_start_action_fleet_manager(self):
		"""Test Fleet Manager can also start action."""
		risk = self._approved_risk()

		with self._acting_as(self.fleet_manager):
			self._apply_workflow(risk, "Start Action")

		self.assertEqual(self._status(risk), "In Progress")

	def test_workflow_close_fleet_manager(self):
		"""Test Fleet Manager can close (In Progress -> Closed)."""
		risk = self._in_progress_risk()

		with self._acting_as(self.fleet_manager):
			self._apply_workflow(risk, "Close")

		self.assertEqual(self._status(risk), "Closed")
		self.assertEqual(self._docstatus(risk), 1)

	def test_workflow_full_lifecycle(self):
		"""Test complete workflow: Draft -> Under Review -> Approved -> In Progress -> Closed."""
		risk = self._create_risk()

		with self._acting_as(self.fleet_manager):
			self._apply_workflow(risk, "Submit for Review")
		self.assertEqual(self._status(risk), "Under Review")

		with self._acting_as(self.fleet_manager):
			self._apply_workflow(risk, "Approve")
		self.assertEqual(self._status(risk), "Approved")

		with self._acting_as(self.workshop_user):
			self._apply_workflow(risk, "Start Action")
		self.assertEqual(self._status(risk), "In Progress")
		risk.reload()
		risk.residual_probability = "2 - Unlikely"
		risk.residual_impact = "3 - Moderate"
		risk.action_effectiveness = "Effective"
		risk.review_date = frappe.utils.today()
		risk.save(ignore_permissions=True)

		with self._acting_as(self.fleet_manager):
			self._apply_workflow(risk, "Close")

		self.assertEqual(self._status(risk), "Closed")
		self.assertEqual(self._docstatus(risk), 1)

	def test_workflow_close_requires_residual_assessment(self):
		risk = self._in_progress_risk(assess_residual=False)

		with self._acting_as(self.fleet_manager), self.assertRaisesRegex(
			frappe.ValidationError, "Complete the residual risk assessment"
		):
			self._apply_workflow(risk, "Close")

		self.assertEqual(self._status(risk), "In Progress")

class TestRiskOpportunityPermissions(IntegrationTestCase):
	"""Test role-based permissions for Risk Opportunity."""

	def setUp(self):
		self.company = _get_test_company()

	def test_permission_fleet_manager_rw(self):
		"""Test Fleet Manager can create, read, write, submit."""
		with patch("frappe.get_roles", return_value=["Fleet Manager"]), \
				patch("frappe.has_permission", return_value=True), \
				patch("sotrama.tp.settings.validate_company_access"), \
				patch("frappe.permissions.has_user_permission", return_value=True):

			from sotrama.permissions import enforce_fleet_company_user_permissions

			doc = frappe._dict({
				"doctype": "Risk Opportunity",
				"company": self.company,
				"owner": "fleet@test.example.com",
			})

			# Should not raise for Fleet Manager
			for ptype in ("create", "read", "write", "submit"):
				enforce_fleet_company_user_permissions(
					doc, user="fleet@test.example.com", ptype=ptype
				)

	def test_permission_workshop_read_only(self):
		"""Test Workshop can read/write/submit but not create/delete per DocType permissions."""
		with patch("frappe.get_roles", return_value=["Workshop"]), \
				patch("frappe.has_permission", return_value=True), \
				patch("frappe.permissions.has_user_permission", return_value=True):

			from sotrama.permissions import enforce_fleet_company_user_permissions

			doc = frappe._dict({
				"doctype": "Risk Opportunity",
				"company": self.company,
				"owner": "workshop@test.example.com",
			})

			# Read, write and submit pass company scoping for Workshop
			for ptype in ("read", "write", "submit"):
				enforce_fleet_company_user_permissions(
					doc, user="workshop@test.example.com", ptype=ptype
				)

			# Note: enforce_fleet_company_user_permissions only checks company scoping
			# The actual role-based create/delete permissions are enforced by Frappe's
			# standard permission system (DocType permissions: create=0, delete=0 for Workshop)

	def test_permission_hr_manager_read(self):
		"""Test HR Manager can read."""
		with patch("frappe.get_roles", return_value=["HR Manager"]), \
				patch("frappe.has_permission", return_value=True), \
				patch("frappe.permissions.has_user_permission", return_value=True):

			from sotrama.permissions import enforce_fleet_company_user_permissions

			doc = frappe._dict({
				"doctype": "Risk Opportunity",
				"company": self.company,
				"owner": "hr@test.example.com",
			})

			enforce_fleet_company_user_permissions(doc, user="hr@test.example.com", ptype="read")

class TestRiskOpportunityListView(IntegrationTestCase):
	"""Test List View behavior including overdue highlighting."""

	def setUp(self):
		self.company = _get_test_company()

	def test_overdue_risk_highlighted_in_list(self):
		"""Test that risks with past deadline are identifiable."""
		# Create overdue risk
		overdue_risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_type": "Risk",
			"probability": "4 - Likely",
			"impact": "4 - Major",
			"risk_description": "Overdue risk",
			"evaluation": "Critical",
			"deadline": "2020-01-01",
			"responsible": "Maintenance Manager",
			"company": self.company,
		})
		overdue_risk.insert(ignore_permissions=True)

		# Create current risk
		current_risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_type": "Opportunity",
			"probability": "2 - Unlikely",
			"impact": "3 - Moderate",
			"risk_description": "Current risk",
			"evaluation": "Moderate",
			"deadline": "2030-12-31",
			"responsible": "Fleet Manager",
			"company": self.company,
		})
		current_risk.insert(ignore_permissions=True)

		# Query with standard filter for overdue
		from frappe.utils import today
		overdue = frappe.get_all(
			"Risk Opportunity",
			filters={"deadline": ["<", today()], "company": self.company},
			fields=["name", "deadline", "evaluation"]
		)

		self.assertEqual(len(overdue), 1)
		self.assertEqual(overdue[0].name, overdue_risk.name)

class TestRiskOpportunityPrintFormat(IntegrationTestCase):
	"""Test Print Format rendering."""

	def setUp(self):
		self.company = _get_test_company()

	def test_print_format_renders(self):
		"""Test that print format renders without error."""
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_type": "Risk",
			"probability": "3 - Possible",
			"impact": "3 - Moderate",
			"residual_probability": "2 - Unlikely",
			"residual_impact": "2 - Minor",
			"risk_description": "Print format test risk",
			"evaluation": "Important",
			"action_plan": "Test action plan",
			"deadline": "2026-12-31",
			"responsible": "Maintenance Manager",
			"evidence_record": "Test evidence",
			"company": self.company,
		})
		risk.insert(ignore_permissions=True)

		# Bundled assets are a build artifact; rendering must not depend on `bench build`.
		with patch("frappe.utils.get_assets_json", return_value={}):
				html = frappe.get_print("Risk Opportunity", risk.name, "Risk Opportunity Record")

		self.assertIn(self.company, html)
		self.assertIn("Risk Opportunity Record", html)
		self.assertIn("RISK AND OPPORTUNITY RECORD", html)
		self.assertIn("Print format test risk", html)
		self.assertIn("Risk Opportunity Record | Version 00", html)
		self.assertNotIn("E.MNG.11", html)
		self.assertIn("Inherent Risk Score", html)
		self.assertIn("Residual Risk Score", html)
		self.assertIn("Action Effectiveness", html)
		self.assertNotIn("Signature:_________________", html)

