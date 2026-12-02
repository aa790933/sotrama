import unittest
from unittest.mock import patch

import frappe

from sotrama.tests.helpers import (
    _delete_test_record,
    _get_test_company,
)


class TestRiskOpportunity(unittest.TestCase):
	"""Test Risk Opportunity DocType, Workflow, and Permissions."""

	@classmethod
	def setUpClass(cls):
		cls.company = _get_test_company()

		# Create a test employee for responsible field testing
		cls.employee = frappe.get_doc({
			"doctype": "Employee",
			"first_name": "Test",
			"last_name": "Employee",
			"company": cls.company,
			"status": "Active",
			"gender": "Male",
			"date_of_birth": "1990-01-01",
			"date_of_joining": "2024-01-01",
		}).insert(ignore_permissions=True)

	@classmethod
	def tearDownClass(cls):
		"""Clean up test employee."""
		if frappe.db.exists("Employee", {"first_name": "Test", "last_name": "Employee"}):
			emp = frappe.get_all("Employee", filters={"first_name": "Test", "last_name": "Employee"}, pluck="name")
			for e in emp:
				frappe.delete_doc("Employee", e, ignore_permissions=True)

	def setUp(self):
		"""Create test dependencies."""
		self.company = self.__class__.company

	def test_create_risk_draft(self):
		"""Test creating a risk in Draft state with company scoping."""
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Test risk: Equipment failure",
			"evaluation": "Important",
			"action_plan": "Implement preventive maintenance",
			"deadline": "2026-12-31",
			"responsible": "Resp. Maintenance",
			"evidence_record": "Maintenance logs",
			"company": self.company,
		})
		risk.insert(ignore_permissions=True)

		self.assertEqual(risk.status, "Draft")
		self.assertEqual(risk.company, self.company)
		self.assertTrue(risk.name.startswith("RISK-"))

		_delete_test_record("Risk Opportunity", risk.name)

	def test_risk_requires_description_and_evaluation(self):
		"""Test that risk_description and evaluation are required."""
		# Missing risk_description
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"evaluation": "Critical",
			"company": self.company,
		})
		with self.assertRaises(frappe.ValidationError):
			risk.insert(ignore_permissions=True)

		# Missing evaluation
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Test risk",
			"company": self.company,
		})
		with self.assertRaises(frappe.ValidationError):
			risk.insert(ignore_permissions=True)

	def test_invalid_responsible_role_rejected(self):
		"""Test that invalid responsible role is rejected."""
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Test risk",
			"evaluation": "Moderate",
			"responsible": "Invalid Role",
			"company": self.company,
		})
		with self.assertRaises(frappe.ValidationError):
			risk.insert(ignore_permissions=True)

	def test_valid_responsible_roles_accepted(self):
		"""Test that all E.MNG.11 responsible roles are accepted."""
		valid_roles = [
			"Resp. Maintenance",
			"Chef de Parc",
			"Resp. Achats",
			"RH",
			"Resp. Maintenance & Chef de Parc",
			"Tous les Responsables"
		]

		for role in valid_roles:
			risk = frappe.get_doc({
				"doctype": "Risk Opportunity",
				"risk_description": f"Test risk for {role}",
				"evaluation": "Important",
				"responsible": role,
				"company": self.company,
			})
			risk.insert(ignore_permissions=True)
			self.assertEqual(risk.responsible, role)
			_delete_test_record("Risk Opportunity", risk.name)

	def test_status_protected_by_workflow(self):
		"""Test that status field cannot be changed directly (system managed)."""
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Test risk",
			"evaluation": "Critical",
			"company": self.company,
		})
		risk.insert(ignore_permissions=True)

		# Attempt to change status directly should fail
		risk.status = "Approved"
		with self.assertRaises(frappe.ValidationError):
			risk.save(ignore_permissions=True)

		_delete_test_record("Risk Opportunity", risk.name)

	def test_company_scoping_enforced(self):
		"""Test that validate_company_access is called for company field."""
		from sotrama.tp.doctype.risk_opportunity.risk_opportunity import RiskOpportunity

		# Create a minimal document instance for testing
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Test risk",
			"evaluation": "Critical",
			"company": "NON_EXISTENT_COMPANY",
		})
		# Don't insert, just use as instance

		with (
			patch("sotrama.tp.settings.validate_company_access") as mock_validate,
			self.assertRaises(frappe.ValidationError)
		):
			RiskOpportunity._validate_company_access(risk)

		mock_validate.assert_called_once_with("NON_EXISTENT_COMPANY", "Risk Opportunity")

	def test_past_deadline_shows_warning(self):
		"""Test that past deadline shows warning but doesn't block."""
		with patch("frappe.msgprint") as mock_msgprint:
			risk = frappe.get_doc({
				"doctype": "Risk Opportunity",
				"risk_description": "Overdue risk",
				"evaluation": "Critical",
				"deadline": "2020-01-01",  # Past date
				"company": self.company,
			})
			# Should not raise, just show msgprint
			risk.insert(ignore_permissions=True)
			self.assertEqual(risk.status, "Draft")

			# Verify warning message was shown
			mock_msgprint.assert_called_once()
			call_args = mock_msgprint.call_args
			self.assertIn("Deadline is in the past", call_args[0][0])
			self.assertEqual(call_args[1]["indicator"], "orange")

		_delete_test_record("Risk Opportunity", risk.name)


class TestRiskOpportunityWorkflow(unittest.TestCase):
	"""Test Risk Opportunity Workflow transitions."""

	@classmethod
	def setUpClass(cls):
		cls.company = _get_test_company()

		# Create test users for different roles
		cls.fleet_manager = cls._create_test_user("fleet_manager", "Fleet Manager")
		cls.hr_manager = cls._create_test_user("hr_manager", "HR Manager")
		cls.workshop_user = cls._create_test_user("workshop_user", "Workshop")
		cls.system_manager = "Administrator"

	@classmethod
	def tearDownClass(cls):
		"""Clean up test users."""
		test_users = [
			"fleet_manager@test.example.com",
			"hr_manager@test.example.com",
			"workshop_user@test.example.com",
		]
		for email in test_users:
			if frappe.db.exists("User", email):
				frappe.delete_doc("User", email, ignore_permissions=True)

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
		self.system_manager = self.__class__.system_manager

	def _create_risk(self, user=None):
		"""Helper to create a risk in Draft state."""
		if user:
			frappe.set_user(user)

		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Workflow test risk",
			"evaluation": "Important",
			"action_plan": "Test action plan",
			"deadline": "2026-12-31",
			"responsible": "Resp. Maintenance",
			"evidence_record": "Test evidence",
			"company": self.company,
		})
		risk.insert(ignore_permissions=True)

		if user:
			frappe.set_user("Administrator")

		return risk

	def test_workflow_submit_for_review_fleet_manager(self):
		"""Test Fleet Manager can submit for review (Draft -> Under Review)."""
		risk = self._create_risk(self.fleet_manager)

		# Submit for review as Fleet Manager
		frappe.set_user(self.fleet_manager)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.submit()
		risk.reload()

		self.assertEqual(risk.status, "Under Review")
		frappe.set_user("Administrator")
		_delete_test_record("Risk Opportunity", risk.name)

	def test_workflow_submit_for_review_denied_for_workshop(self):
		"""Test Workshop cannot submit for review."""
		risk = self._create_risk(self.workshop_user)

		frappe.set_user(self.workshop_user)
		risk = frappe.get_doc("Risk Opportunity", risk.name)

		with self.assertRaises(frappe.PermissionError):
			risk.submit()

		risk.reload()
		self.assertEqual(risk.status, "Draft")
		frappe.set_user("Administrator")
		_delete_test_record("Risk Opportunity", risk.name)

	def test_workflow_approve_fleet_manager(self):
		"""Test Fleet Manager can approve (Under Review -> Approved)."""
		risk = self._create_risk(self.fleet_manager)

		# Submit for review as Fleet Manager
		frappe.set_user(self.fleet_manager)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.submit()
		risk.reload()

		# Approve as Fleet Manager
		risk.run_method("approve")
		risk.reload()

		self.assertEqual(risk.status, "Approved")
		frappe.set_user("Administrator")
		_delete_test_record("Risk Opportunity", risk.name)

	def test_workflow_approve_hr_manager(self):
		"""Test HR Manager can approve (Under Review -> Approved)."""
		risk = self._create_risk(self.fleet_manager)

		# Submit for review as Fleet Manager
		frappe.set_user(self.fleet_manager)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.submit()
		risk.reload()

		# Approve as HR Manager
		frappe.set_user(self.hr_manager)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.run_method("approve")
		risk.reload()

		self.assertEqual(risk.status, "Approved")
		frappe.set_user("Administrator")
		_delete_test_record("Risk Opportunity", risk.name)

	def test_workflow_approve_denied_for_workshop(self):
		"""Test Workshop cannot approve."""
		risk = self._create_risk(self.fleet_manager)

		# Submit for review as Fleet Manager
		frappe.set_user(self.fleet_manager)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.submit()
		risk.reload()

		frappe.set_user(self.workshop_user)
		risk = frappe.get_doc("Risk Opportunity", risk.name)

		with self.assertRaises(frappe.PermissionError):
			risk.run_method("approve")

		risk.reload()
		self.assertEqual(risk.status, "Under Review")
		frappe.set_user("Administrator")
		_delete_test_record("Risk Opportunity", risk.name)

	def test_workflow_start_action_workshop(self):
		"""Test Workshop can start action (Approved -> In Progress)."""
		risk = self._create_risk(self.fleet_manager)

		# Submit for review as Fleet Manager
		frappe.set_user(self.fleet_manager)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.submit()
		risk.reload()

		# Approve as Fleet Manager
		risk.run_method("approve")
		risk.reload()

		# Start action as Workshop
		frappe.set_user(self.workshop_user)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.run_method("start_action")
		risk.reload()

		self.assertEqual(risk.status, "In Progress")
		frappe.set_user("Administrator")
		_delete_test_record("Risk Opportunity", risk.name)

	def test_workflow_start_action_fleet_manager(self):
		"""Test Fleet Manager can also start action."""
		risk = self._create_risk(self.fleet_manager)

		# Submit for review as Fleet Manager
		frappe.set_user(self.fleet_manager)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.submit()
		risk.reload()

		# Approve as Fleet Manager
		risk.run_method("approve")
		risk.reload()

		# Start action as Fleet Manager
		risk.run_method("start_action")
		risk.reload()

		self.assertEqual(risk.status, "In Progress")
		frappe.set_user("Administrator")
		_delete_test_record("Risk Opportunity", risk.name)

	def test_workflow_close_fleet_manager(self):
		"""Test Fleet Manager can close (In Progress -> Closed)."""
		risk = self._create_risk(self.fleet_manager)

		# Submit for review as Fleet Manager
		frappe.set_user(self.fleet_manager)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.submit()
		risk.reload()

		# Approve as Fleet Manager
		risk.run_method("approve")
		risk.reload()

		# Start action as Fleet Manager
		risk.run_method("start_action")
		risk.reload()

		# Close as Fleet Manager
		risk.run_method("close")
		risk.reload()

		self.assertEqual(risk.status, "Closed")
		self.assertEqual(risk.docstatus, 1)
		frappe.set_user("Administrator")
		_delete_test_record("Risk Opportunity", risk.name)

	def test_workflow_full_lifecycle(self):
		"""Test complete workflow: Draft -> Under Review -> Approved -> In Progress -> Closed."""
		risk = self._create_risk(self.fleet_manager)

		# Fleet Manager submits
		frappe.set_user(self.fleet_manager)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.submit()
		self.assertEqual(risk.status, "Under Review")

		# Fleet Manager approves
		risk.run_method("approve")
		self.assertEqual(risk.status, "Approved")

		# Workshop starts action
		frappe.set_user(self.workshop_user)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.run_method("start_action")
		self.assertEqual(risk.status, "In Progress")

		# Fleet Manager closes
		frappe.set_user(self.fleet_manager)
		risk = frappe.get_doc("Risk Opportunity", risk.name)
		risk.run_method("close")
		self.assertEqual(risk.status, "Closed")
		self.assertEqual(risk.docstatus, 1)

		frappe.set_user("Administrator")
		_delete_test_record("Risk Opportunity", risk.name)


class TestRiskOpportunityPermissions(unittest.TestCase):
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
			enforce_fleet_company_user_permissions(doc, "create")
			enforce_fleet_company_user_permissions(doc, "read")
			enforce_fleet_company_user_permissions(doc, "write")
			enforce_fleet_company_user_permissions(doc, "submit")

	def test_permission_workshop_read_only(self):
		"""Test Workshop can read/write/submit but not create/delete per DocType permissions."""
		with patch("frappe.get_roles", return_value=["Workshop"]), \
		     patch("frappe.has_permission", return_value=True):

			from sotrama.permissions import enforce_fleet_company_user_permissions

			doc = frappe._dict({
				"doctype": "Risk Opportunity",
				"company": self.company,
				"owner": "workshop@test.example.com",
			})

			# Read should work (company scoping)
			enforce_fleet_company_user_permissions(doc, "read")

			# Write and submit should work (company scoping allows, role permissions allow)
			enforce_fleet_company_user_permissions(doc, "write")
			enforce_fleet_company_user_permissions(doc, "submit")

			# Note: enforce_fleet_company_user_permissions only checks company scoping
			# The actual role-based create/delete permissions are enforced by Frappe's
			# standard permission system (DocType permissions: create=0, delete=0 for Workshop)

	def test_permission_hr_manager_read(self):
		"""Test HR Manager can read."""
		with patch("frappe.get_roles", return_value=["HR Manager"]), \
		     patch("frappe.has_permission", return_value=True):

			from sotrama.permissions import enforce_fleet_company_user_permissions

			doc = frappe._dict({
				"doctype": "Risk Opportunity",
				"company": self.company,
				"owner": "hr@test.example.com",
			})

			enforce_fleet_company_user_permissions(doc, "read")


class TestRiskOpportunityListView(unittest.TestCase):
	"""Test List View behavior including overdue highlighting."""

	def setUp(self):
		self.company = _get_test_company()

	def test_overdue_risk_highlighted_in_list(self):
		"""Test that risks with past deadline are identifiable."""
		# Create overdue risk
		overdue_risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Overdue risk",
			"evaluation": "Critical",
			"deadline": "2020-01-01",
			"responsible": "Resp. Maintenance",
			"company": self.company,
		})
		overdue_risk.insert(ignore_permissions=True)

		# Create current risk
		current_risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Current risk",
			"evaluation": "Moderate",
			"deadline": "2030-12-31",
			"responsible": "Chef de Parc",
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

		_delete_test_record("Risk Opportunity", overdue_risk.name)
		_delete_test_record("Risk Opportunity", current_risk.name)


class TestRiskOpportunityPrintFormat(unittest.TestCase):
	"""Test Print Format rendering."""

	def setUp(self):
		self.company = _get_test_company()

	def test_print_format_renders(self):
		"""Test that print format renders without error."""
		risk = frappe.get_doc({
			"doctype": "Risk Opportunity",
			"risk_description": "Print format test risk",
			"evaluation": "Important",
			"action_plan": "Test action plan",
			"deadline": "2026-12-31",
			"responsible": "Resp. Maintenance",
			"evidence_record": "Test evidence",
			"company": self.company,
		})
		risk.insert(ignore_permissions=True)

		# Ensure bundled_assets is initialized for print format rendering in test env
		frappe.local.bundled_assets = {}

		# Render
		html = frappe.get_print("Risk Opportunity", risk.name, "Risk Register Entry")

		self.assertIn("SOTRAMA", html)
		self.assertIn("E.MNG.11", html)
		self.assertIn("REGISTRE DES RISQUES ET OPPORTUNITÉS", html)
		self.assertIn("Print format test risk", html)
		self.assertIn("Pilote du processus", html)
		self.assertIn("Responsable", html)
		self.assertIn("Directeur Général", html)

		_delete_test_record("Risk Opportunity", risk.name)


if __name__ == "__main__":
	unittest.main()