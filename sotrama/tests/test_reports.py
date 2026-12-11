import importlib
import json
import uuid
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from sotrama.tests.helpers import _sotrama_package_path


class TestFleetReports(IntegrationTestCase):
    """Domain-focused integration coverage extracted from the former setup monolith."""

    def test_company_link_lookup_is_allowlisted_and_create_scoped(self):
        from sotrama.tp.settings import (
            COMPANY_LINK_LOOKUP_DOCTYPES,
            search_companies_for_doctype,
        )

        for applicable_for in COMPANY_LINK_LOOKUP_DOCTYPES:
            with self.subTest(applicable_for=applicable_for):
                with (
                    patch("sotrama.tp.settings.frappe.has_permission") as has_permission,
                    patch(
                        "sotrama.tp.settings._search_company_names",
                        return_value=[("SOTRAMA CI",)],
                    ) as search_companies,
                ):
                    result = search_companies_for_doctype(
                        "Company",
                        "SOT",
                        "name",
                        0,
                        20,
                        filters={"applicable_for": applicable_for},
                    )

                self.assertEqual(result, [("SOTRAMA CI",)])
                has_permission.assert_called_once_with(
                    applicable_for, "create", throw=True
                )
                search_companies.assert_called_once_with(
                    "SOT", 0, 20, applicable_for=applicable_for
                )

        with self.assertRaises(frappe.PermissionError):
            search_companies_for_doctype(
                "Company",
                "SOT",
                "name",
                0,
                20,
                filters={"applicable_for": "Employee"},
            )

    def test_fleet_report_roles_receive_company_select(self):
        """Fleet report roles need select on Company for its link lookup.

        Read is granted by the standard Company DocPerms that Frappe copies into
        Custom DocPerm, so this asserts the Sotrama-owned part only.
        """
        for role in ("Fleet Manager", "Workshop"):
            with self.subTest(role=role):
                permission = frappe.db.get_value(
                    "Custom DocPerm",
                    {
                        "parent": "Company",
                        "role": role,
                        "permlevel": 0,
                        "if_owner": 0,
                    },
                    ["select", "read"],
                    as_dict=True,
                )
                self.assertTrue(permission and permission.select)

    def test_fleet_report_company_filters_use_permission_scoped_link_lookup(self):
        for report in (
            "fleet_cost_analysis",
            "upcoming_document_expiries",
            "equipment_register",
            "preventive_maintenance_summary",
            "equipment_history",
        ):
            with self.subTest(report=report):
                source = (
                    _sotrama_package_path() / "tp" / "report" / report / f"{report}.js"
                ).read_text(encoding="utf-8")
                self.assertIn('fieldtype: "Link"', source)
                self.assertIn('options: "Company"', source)
                self.assertIn(
                    "sotrama.tp.settings.search_fleet_report_companies", source
                )
                if 'fieldname: "vehicle"' in source:
                    self.assertIn("on_change(report)", source)
                    self.assertIn('report.set_filter_value("vehicle", "")', source)

    def test_equipment_register_uses_company_scoped_permission_aware_fleet_list(self):
        from sotrama.tp.report.equipment_register.equipment_register import execute

        with patch.object(frappe, "get_list", return_value=[]) as get_list:
            columns, rows = execute(frappe._dict(company="COMPANY-A"))
        self.assertEqual(rows, [])
        self.assertEqual(
            {column["fieldname"] for column in columns},
            {
                "name",
                "license_plate",
                "vehicle_category",
                "vehicle_make",
                "model",
                "year_of_manufacture",
                "chassis_no",
                "current_location",
                "department",
                "company",
            },
        )
        column_map = {column["fieldname"]: column for column in columns}
        self.assertEqual(column_map["name"]["options"], "Fleet Vehicle")
        self.assertEqual(column_map["vehicle_make"]["options"], "Vehicle Make")
        self.assertEqual(column_map["model"]["options"], "Vehicle Model")
        self.assertEqual(column_map["department"]["options"], "Department")
        self.assertEqual(column_map["company"]["options"], "Company")
        self.assertEqual(get_list.call_args.args[0], "Fleet Vehicle")
        self.assertIn(["company", "=", "COMPANY-A"], get_list.call_args.kwargs["filters"])

    def test_preventive_maintenance_summary_shows_intervals_and_job_type_details(self):
        from sotrama.tp.report.preventive_maintenance_summary.preventive_maintenance_summary import (
            execute,
        )

        vehicle = frappe._dict(
            name="VEH-MAINT-TEST",
            license_plate="MAINT-TEST",
            vehicle_make="CAT",
            model="320D",
            company="COMPANY-A",
            current_odometer=12500,
            current_engine_hours=820,
        )
        plan = frappe._dict(
            name="FMP-MAINT-TEST",
            vehicle=vehicle.name,
            job_type="Oil and Filter Service",
            schedule_type="Mileage",
            interval_months=None,
            interval_km=5000,
            interval_hours=None,
            next_due_date=None,
            next_due_odometer=15000,
            next_due_engine_hours=None,
            last_service_date="2026-10-01",
            last_service_odometer=10000,
            last_service_engine_hours=None,
        )
        job_type = frappe._dict(
            name=plan.job_type,
            job_category="Engine",
            description="<p>Replace engine oil and filter</p>",
            standard_labour_hours=2,
        )
        with patch.object(
            frappe, "get_list", side_effect=[[vehicle], [plan], [job_type]]
        ) as get_list:
            columns, rows = execute(frappe._dict(company="COMPANY-A"))

        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["current_odometer"], 12500)
        self.assertEqual(row["current_engine_hours"], 820)
        self.assertEqual(row["interval_km"], 5000)
        self.assertEqual(row["next_due_odometer"], 15000)
        self.assertEqual(row["job_category"], "Engine")
        self.assertEqual(row["service_description"], "Replace engine oil and filter")
        self.assertEqual(row["due_status"], "Upcoming")
        self.assertEqual(row["standard_labour_hours"], 2)
        self.assertEqual(get_list.call_count, 3)
        self.assertEqual(get_list.call_args_list[2].args[0], "Maintenance Job Type")
        column_map = {column["fieldname"]: column for column in columns}
        self.assertEqual(column_map["company"]["options"], "Company")
        self.assertEqual(column_map["interval_km"]["fieldtype"], "Float")
        self.assertEqual(column_map["interval_hours"]["fieldtype"], "Float")
        self.assertEqual(column_map["interval_months"]["fieldtype"], "Int")
        self.assertEqual(column_map["due_status"]["label"], "Due Status")

    def test_preventive_maintenance_due_status_uses_exact_due_thresholds(self):
        from sotrama.tp.report.preventive_maintenance_summary.preventive_maintenance_summary import (
            get_due_status,
        )

        cases = (
            ("Calendar", "2026-12-05", None, None, None, "2026-12-06", "Overdue"),
            ("Calendar", "2026-12-06", None, None, None, "2026-12-06", "Due"),
            ("Calendar", "2026-12-07", None, None, None, "2026-12-06", "Upcoming"),
            ("Calendar", None, None, None, None, "2026-12-06", "Not Set"),
            ("Mileage", None, 1000, None, 1001, "2026-12-06", "Overdue"),
            ("Mileage", None, 1000, None, 1000, "2026-12-06", "Due"),
            ("Mileage", None, 1000, None, 999, "2026-12-06", "Upcoming"),
            ("Mileage", None, 1000, None, None, "2026-12-06", "Meter Unavailable"),
            ("Operating Hours", None, None, 100, 101, "2026-12-06", "Overdue"),
            ("Operating Hours", None, None, 100, 100, "2026-12-06", "Due"),
            ("Operating Hours", None, None, 100, 99, "2026-12-06", "Upcoming"),
        )
        for schedule_type, due_date, due_km, due_hours, current_meter, as_of, expected in cases:
            plan = frappe._dict(
                schedule_type=schedule_type,
                next_due_date=due_date,
                next_due_odometer=due_km,
                next_due_engine_hours=due_hours,
            )
            vehicle = frappe._dict(
                current_odometer=current_meter if schedule_type == "Mileage" else None,
                current_engine_hours=current_meter if schedule_type == "Operating Hours" else None,
            )
            with self.subTest(schedule_type=schedule_type, expected=expected):
                self.assertEqual(get_due_status(plan, vehicle, as_of), expected)

    def test_fleet_report_company_lookup_uses_only_permission_visible_vehicles(self):
        from sotrama.tp.settings import search_fleet_report_companies

        with (
            patch("sotrama.tp.settings.frappe.has_permission") as has_permission,
            patch(
                "sotrama.tp.settings.frappe.get_list",
                return_value=[frappe._dict(company="SOTRAMA")],
            ) as get_list,
        ):
            result = search_fleet_report_companies("Company", "SOT", "name", 0, 20)

        has_permission.assert_called_once_with("Fleet Vehicle", "read", throw=True)
        get_list.assert_called_once_with(
            "Fleet Vehicle",
            fields=["company"],
            filters=[
                ["docstatus", "=", 1],
                ["company", "like", "%SOT%"],
            ],
            group_by="company",
            order_by="company asc",
            offset=0,
            limit=20,
        )
        self.assertEqual(result, [["SOTRAMA"]])

        with (
            patch(
                "sotrama.tp.settings.frappe.has_permission",
                side_effect=frappe.PermissionError,
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            search_fleet_report_companies("Company", "", "name", 0, 20)

    def test_risk_report_company_lookup_uses_only_permission_visible_risk_records(self):
        from sotrama.tp.report.risk_and_opportunity_register.risk_and_opportunity_register import (
            search_risk_opportunity_companies,
        )

        with (
            patch(
                "sotrama.tp.report.risk_and_opportunity_register.risk_and_opportunity_register.frappe.has_permission"
            ) as has_permission,
            patch(
                "sotrama.tp.report.risk_and_opportunity_register.risk_and_opportunity_register.frappe.get_list",
                return_value=[frappe._dict(company="SOTRAMA")],
            ) as get_list,
        ):
            result = search_risk_opportunity_companies("Company", "SOT", "name", 0, 20)

        has_permission.assert_called_once_with("Risk Opportunity", "read", throw=True)
        get_list.assert_called_once_with(
            "Risk Opportunity",
            fields=["company"],
            filters=[["company", "like", "%SOT%"]],
            group_by="company",
            order_by="company asc",
            offset=0,
            limit=20,
        )
        self.assertEqual(result, [["SOTRAMA"]])

        with (
            patch(
                "sotrama.tp.report.risk_and_opportunity_register.risk_and_opportunity_register.frappe.has_permission",
                side_effect=frappe.PermissionError,
            ),
            self.assertRaises(frappe.PermissionError),
        ):
            search_risk_opportunity_companies("Company", "", "name", 0, 20)

    def test_fleet_reports_have_reference_doctypes(self):
        self.assertEqual(
            frappe.get_value("Report", "Fleet Cost Analysis", "ref_doctype"), "Fleet Vehicle"
        )
        self.assertEqual(
            frappe.get_value("Report", "Upcoming Document Expiries", "ref_doctype"),
            "Fleet Vehicle",
        )
        for name, doctype in (
            ("Fleet Cost Analysis", "Fleet Vehicle"),
            ("Upcoming Document Expiries", "Fleet Vehicle"),
            ("Equipment Register", "Fleet Vehicle"),
            ("Preventive Maintenance Summary", "Fleet Maintenance Plan"),
            ("Equipment History", "Fleet Vehicle"),
            ("Risk and Opportunity Register", "Risk Opportunity"),
        ):
            with self.subTest(report=name):
                self.assertEqual(frappe.get_value("Report", name, "report_name"), name)
                self.assertEqual(frappe.get_value("Report", name, "ref_doctype"), doctype)

    def test_workshop_can_open_reports_listed_in_the_shared_fleet_workspace(self):
        from frappe.desk.query_report import get_report_doc, run

        user = f"fleet-workshop-reports-{uuid.uuid4().hex[:8]}@example.invalid"
        frappe.get_doc(
            {
                "doctype": "User",
                "email": user,
                "first_name": "Fleet Workshop Reports",
                "send_welcome_email": 0,
            }
        ).insert(ignore_permissions=True).add_roles("Workshop")
        company_names = frappe.get_all("Company", pluck="name", limit=1)
        self.assertTrue(company_names, "The integration site must provide a Company fixture")
        vehicle = frappe.new_doc("Fleet Vehicle")
        vehicle.company = company_names[0]
        vehicle.license_plate = f"RPT-{uuid.uuid4().hex[:8].upper()}"
        vehicle.vehicle_category = "Truck"
        vehicle.insert(ignore_permissions=True)
        vehicle.submit()
        self.assertFalse(
            frappe.defaults.get_user_default("Company", user),
            "The Workshop report test user must exercise the no-Default-Company path",
        )
        report_vehicle_filters = {
            "Equipment History",
            "Upcoming Document Expiries",
            "Preventive Maintenance Summary",
        }
        self.addCleanup(frappe.set_user, "Administrator")
        frappe.set_user(user)

        for report_name, ref_doctype in (
            ("Equipment History", "Fleet Vehicle"),
            ("Equipment Register", "Fleet Vehicle"),
            ("Upcoming Document Expiries", "Fleet Vehicle"),
            ("Preventive Maintenance Summary", "Fleet Maintenance Plan"),
            ("Risk and Opportunity Register", "Risk Opportunity"),
        ):
            with self.subTest(report=report_name):
                report = get_report_doc(report_name)
                self.assertEqual(report.ref_doctype, ref_doctype)

                # Exercise Frappe's real report runner as Workshop, including
                # the reference DocType report permission and each script's
                # permission-aware reads of its supporting DocTypes.
                result = run(
                    report_name,
                    filters={},
                    are_default_filters=False,
                )
                self.assertIsInstance(result.get("columns"), list)
                self.assertIsInstance(result.get("result"), list)

                filters = {"company": company_names[0]}
                js_filters = [
                    {"fieldname": "company", "fieldtype": "Link", "options": "Company"}
                ]
                if report_name in report_vehicle_filters:
                    filters["vehicle"] = vehicle.name
                    js_filters.append(
                        {
                            "fieldname": "vehicle",
                            "fieldtype": "Link",
                            "options": "Fleet Vehicle",
                        }
                    )
                filtered_result = run(
                    report_name,
                    filters=filters,
                    are_default_filters=False,
                    js_filters=js_filters,
                )
                self.assertIsInstance(filtered_result.get("result"), list)

    def test_fleet_cost_analysis_executes_for_fleet_manager_but_not_workshop(self):
        from frappe.desk.query_report import get_report_doc, run

        company = frappe.get_value("Company", {}, "name")
        self.assertTrue(company, "The integration site must provide a Company fixture")
        vehicle = frappe.new_doc("Fleet Vehicle")
        vehicle.company = company
        vehicle.license_plate = f"COST-RPT-{uuid.uuid4().hex[:8].upper()}"
        vehicle.vehicle_category = "Truck"
        vehicle.insert(ignore_permissions=True)
        vehicle.submit()

        manager = f"fleet-manager-reports-{uuid.uuid4().hex[:8]}@example.invalid"
        workshop = f"fleet-workshop-cost-{uuid.uuid4().hex[:8]}@example.invalid"
        for email, role, first_name in (
            (manager, "Fleet Manager", "Fleet Manager Reports"),
            (workshop, "Workshop", "Fleet Workshop Cost"),
        ):
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": first_name,
                    "send_welcome_email": 0,
                }
            ).insert(ignore_permissions=True).add_roles(role)

        self.addCleanup(frappe.set_user, "Administrator")
        frappe.set_user(manager)
        self.assertFalse(frappe.defaults.get_user_default("Company", manager))
        report = get_report_doc("Fleet Cost Analysis")
        self.assertEqual(report.ref_doctype, "Fleet Vehicle")
        result = run("Fleet Cost Analysis", filters={}, are_default_filters=False)
        self.assertIsInstance(result.get("columns"), list)
        self.assertIsInstance(result.get("result"), list)
        filtered_result = run(
            "Fleet Cost Analysis",
            filters={"company": company, "vehicle": vehicle.name},
            are_default_filters=False,
            js_filters=[
                {"fieldname": "company", "fieldtype": "Link", "options": "Company"},
                {"fieldname": "vehicle", "fieldtype": "Link", "options": "Fleet Vehicle"},
            ],
        )
        self.assertIsInstance(filtered_result.get("result"), list)

        frappe.set_user(workshop)
        with self.assertRaises(frappe.PermissionError):
            get_report_doc("Fleet Cost Analysis")

    def test_workshop_report_company_lookup_and_results_obey_company_user_permissions(self):
        from sotrama.tp.settings import search_fleet_report_companies  # noqa: I001
        from frappe.desk.query_report import run  # noqa: I001

        permitted_company = frappe.get_value("Company", {}, "name")
        self.assertTrue(permitted_company)
        base_company = frappe.get_doc("Company", permitted_company)
        other_company = frappe.new_doc("Company")
        other_company.company_name = f"Report Isolation {uuid.uuid4().hex[:8]}"
        other_company.abbr = f"R{uuid.uuid4().hex[:3].upper()}"
        other_company.default_currency = base_company.default_currency or "DZD"
        other_company.country = base_company.country or "Algeria"
        other_company.create_chart_of_accounts_based_on = "Existing Company"
        other_company.existing_company = permitted_company
        other_company.insert(ignore_permissions=True)

        vehicles = []
        for company in (permitted_company, other_company.name):
            vehicle = frappe.new_doc("Fleet Vehicle")
            vehicle.company = company
            vehicle.license_plate = f"ISO-RPT-{uuid.uuid4().hex[:8].upper()}"
            vehicle.vehicle_category = "Truck"
            vehicle.insert(ignore_permissions=True)
            vehicle.submit()
            vehicles.append(vehicle.name)

        user = f"fleet-workshop-company-scope-{uuid.uuid4().hex[:8]}@example.invalid"
        frappe.get_doc(
            {
                "doctype": "User",
                "email": user,
                "first_name": "Fleet Workshop Company Scope",
                "send_welcome_email": 0,
            }
        ).insert(ignore_permissions=True).add_roles("Workshop")
        frappe.get_doc(
            {
                "doctype": "User Permission",
                "user": user,
                "allow": "Company",
                "for_value": permitted_company,
                "apply_to_all_doctypes": 1,
            }
        ).insert(ignore_permissions=True)

        self.addCleanup(frappe.set_user, "Administrator")
        frappe.set_user(user)
        company_options = search_fleet_report_companies("Company", "", "name", 0, 20)
        option_names = {row[0] for row in company_options}
        self.assertIn(permitted_company, option_names)
        self.assertNotIn(other_company.name, option_names)
        self.assertFalse(
            frappe.has_permission(
                "Company", "select", doc=other_company.name, user=user
            ),
            "Company.select must still honor the user's Company User Permission",
        )

        result = run(
            "Equipment Register",
            filters={"company": permitted_company},
            are_default_filters=False,
            js_filters=[
                {"fieldname": "company", "fieldtype": "Link", "options": "Company"}
            ],
        )
        result_text = str(result.get("result", []))
        self.assertIn(vehicles[0], result_text)
        self.assertNotIn(vehicles[1], result_text)

    def test_script_reports_import_through_the_official_frappe_module_path(self):
        from frappe.core.doctype.report.report import get_report_module_dotted_path

        for report_name in (
            "Equipment Register",
            "Preventive Maintenance Summary",
            "Equipment History",
            "Risk and Opportunity Register",
        ):
            with self.subTest(report=report_name):
                module_path = get_report_module_dotted_path("TP", report_name)
                module = importlib.import_module(module_path)
                self.assertTrue(callable(getattr(module, "execute", None)), module_path)

    def test_risk_opportunity_register_uses_permission_scoped_company_filtered_list(self):
        from sotrama.tp.report.risk_and_opportunity_register.risk_and_opportunity_register import (
            execute,
        )

        with patch.object(
            frappe,
            "get_list",
            return_value=[
                frappe._dict(
                    name="RISK-001",
                    company="COMPANY-A",
                    risk_description="<p>Equipment failure</p>",
                    evaluation="Important",
                    responsible="Maintenance Manager",
                    deadline="2026-12-31",
                    action_plan="<p>Preventive maintenance</p>",
                    evidence_record="<p>Maintenance log</p>",
                    status="Approved",
                )
            ],
        ) as get_list:
            columns, rows = execute(
                frappe._dict(
                    company="COMPANY-A",
                    status="Approved",
                    deadline_from="2026-01-01",
                    deadline_to="2026-12-31",
                )
            )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].risk_description, "Equipment failure")
        self.assertEqual(rows[0].action_plan, "Preventive maintenance")
        self.assertEqual(rows[0].evidence_record, "Maintenance log")
        self.assertIn("risk_description", {column["fieldname"] for column in columns})
        self.assertEqual(get_list.call_args.args[0], "Risk Opportunity")
        self.assertIn(["company", "=", "COMPANY-A"], get_list.call_args.kwargs["filters"])
        self.assertIn(["status", "=", "Approved"], get_list.call_args.kwargs["filters"])
        self.assertIn(["deadline", ">=", "2026-01-01"], get_list.call_args.kwargs["filters"])

    def test_fleet_cost_report_uses_company_currency_for_cost_fields(self):
        from sotrama.tp.report.fleet_cost_analysis.fleet_cost_analysis import (
            get_columns,
            get_data,
        )

        self.assertFalse(
            frappe.get_value("Report", "Fleet Cost Analysis", "add_total_row")
        )
        columns = {column["fieldname"]: column for column in get_columns()}
        self.assertEqual(columns["company"]["fieldtype"], "Link")
        self.assertEqual(columns["company"]["options"], "Company")
        self.assertEqual(columns["currency"]["fieldtype"], "Link")
        self.assertEqual(columns["currency"]["options"], "Currency")
        for fieldname in (
            "maintenance_cost",
            "other_costs",
            "depreciation",
            "recorded_cost_before_depreciation",
            "total_cost",
            "recorded_cost_per_km",
            "cost_per_km",
        ):
            self.assertEqual(columns[fieldname]["options"], "currency")

        visible_vehicle = frappe._dict(
            {
                "name": "VEH-REPORT-TEST",
                "license_plate": "TEST-REPORT",
                "company": "Test Company",
                "acquisition_date": None,
                "acquisition_value": 0,
                "depreciation_rate": 0,
                "salvage_value": 0,
            }
        )
        with (
            patch.object(
                frappe,
                "get_list",
                side_effect=[[visible_vehicle], [], []],
            ),
            patch.object(
                frappe,
                "get_all",
                return_value=[frappe._dict(name="Test Company", default_currency="DZD")],
            ),
            patch.object(frappe.db, "get_default", return_value="USD"),
        ):
            rows = get_data(frappe._dict())

        self.assertEqual(rows[0]["currency"], "DZD")

    def test_equipment_history_report_includes_company_and_uses_company_currency(self):
        from sotrama.tp.report.equipment_history.equipment_history import (
            execute,
        )

        vehicle = frappe._dict(
            name="VEH-HISTORY-TEST",
            license_plate="HISTORY-TEST",
            company="Test Company",
            currency="DZD",
        )
        job = frappe._dict(
            name="JC-HISTORY-TEST",
            vehicle=vehicle.name,
            job_date="2026-12-05",
            job_nature="Scheduled Service",
            job_type="Preventive",
            work_performed="Oil and filter service",
            total_parts_cost=1200,
            total_labour_cost=800,
            total_other_cost=100,
            total_cost=2100,
            downtime_hours=2,
            linked_breakdown_incident=None,
            supplier=None,
        )
        company = frappe._dict(name="Test Company", default_currency="DZD")
        labour = frappe._dict(parent=job.name, mechanic_name="Mechanic A", hours=2)
        part = frappe._dict(parent=job.name, item_name="Oil Filter", quantity=1)

        with (
            patch.object(frappe, "get_list", side_effect=[[vehicle], [job]]),
            patch.object(
                frappe, "get_all", side_effect=[[company], [labour], [part]]
            ) as get_all,
        ):
            columns, rows = execute(frappe._dict(company="Test Company"))

        company_column = next(column for column in columns if column["fieldname"] == "company")
        cost_column = next(column for column in columns if column["fieldname"] == "cost")
        subcontractor_column = next(
            column for column in columns if column["fieldname"] == "subcontractor"
        )
        self.assertEqual(company_column["fieldtype"], "Link")
        self.assertEqual(company_column["options"], "Company")
        self.assertEqual(cost_column["options"], "company_currency")
        self.assertEqual(subcontractor_column["fieldtype"], "Link")
        self.assertEqual(subcontractor_column["options"], "Supplier")
        self.assertEqual(rows[0]["company"], "Test Company")
        self.assertEqual(rows[0]["company_currency"], "DZD")
        self.assertEqual(rows[0]["preventive"], 1)
        self.assertEqual(rows[0]["corrective"], 0)
        self.assertEqual(get_all.call_args_list[0].args[0], "Company")
        self.assertEqual(
            get_all.call_args_list[0].kwargs["filters"]["name"],
            ["in", ["Test Company"]],
        )
        for child_call in get_all.call_args_list[1:]:
            self.assertEqual(
                child_call.kwargs["filters"]["parent"],
                ["in", ["JC-HISTORY-TEST"]],
            )

    def test_equipment_history_classifies_only_explicit_corrective_job_natures(self):
        from sotrama.tp.report.equipment_history.equipment_history import (
            get_job_nature_flags,
        )

        self.assertEqual(get_job_nature_flags("Scheduled Service"), (1, 0))
        self.assertEqual(get_job_nature_flags("Repair"), (0, 1))
        self.assertEqual(get_job_nature_flags("Breakdown"), (0, 1))
        self.assertEqual(get_job_nature_flags("Inspection"), (0, 0))
        self.assertEqual(get_job_nature_flags("Accident"), (0, 0))
        self.assertEqual(get_job_nature_flags("Accidental"), (0, 0))

    def test_document_expiry_report_rejects_unbounded_alert_windows(self):
        from sotrama.tp.report.upcoming_document_expiries.upcoming_document_expiries import (
            get_data,
        )

        with (
            patch(
                "sotrama.tp.report.upcoming_document_expiries.upcoming_document_expiries.get_tp_setting",
                return_value=30,
            ),
            self.assertRaises(frappe.ValidationError),
        ):
            get_data(frappe._dict({"alert_days": 3651}))

    def test_document_expiry_report_scopes_child_rows_to_permission_visible_vehicles(
        self,
    ):
        from frappe.utils import add_days, today

        from sotrama.tp.report.upcoming_document_expiries.upcoming_document_expiries import (
            get_data,
        )

        visible_vehicle = frappe._dict(
            name="VEH-REPORT-A",
            docstatus=1,
            license_plate="REPORT-A",
            company="COMPANY-A",
        )
        visible_document = frappe._dict(
            parent="VEH-REPORT-A",
            document_type="Insurance Certificate",
            expiry_date=add_days(today(), 5),
            status="Active",
        )
        with (
            patch(
                "sotrama.tp.report.upcoming_document_expiries.upcoming_document_expiries.get_tp_setting",
                return_value=30,
            ),
            patch.object(
                frappe, "get_list", return_value=[visible_vehicle]
            ) as get_list,
            patch.object(frappe, "get_all", return_value=[visible_document]) as get_all,
            patch(
                "sotrama.tp.report.upcoming_document_expiries.upcoming_document_expiries._",
                side_effect=lambda message: (
                    "Certificat d'assurance"
                    if message == "Insurance Certificate"
                    else message
                ),
            ),
        ):
            rows = get_data(frappe._dict(company="COMPANY-A", vehicle="VEH-REPORT-A"))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["document_type"], "Certificat d'assurance")
        vehicle_filters = get_list.call_args.kwargs["filters"]
        self.assertIn(["docstatus", "=", 1], vehicle_filters)
        self.assertIn(["company", "=", "COMPANY-A"], vehicle_filters)
        self.assertIn(["name", "=", "VEH-REPORT-A"], vehicle_filters)
        self.assertEqual(
            get_all.call_args.kwargs["filters"]["parent"],
            ["in", ["VEH-REPORT-A"]],
        )
        self.assertEqual(
            get_all.call_args.kwargs["filters"]["parentfield"],
            "vehicle_documents",
        )

    def test_fleet_cost_report_scopes_aggregates_to_permission_visible_vehicles(self):
        from sotrama.tp.report.fleet_cost_analysis.fleet_cost_analysis import get_data

        visible_vehicle = frappe._dict(
            name="VEH-COST-A",
            docstatus=1,
            license_plate="COST-A",
            company="COMPANY-A",
            acquisition_date=None,
            acquisition_value=0,
            depreciation_rate=0,
            salvage_value=0,
        )
        maintenance_row = frappe._dict(
            vehicle="VEH-COST-A", parts_cost=100, labour_cost=50, other_cost=10
        )
        distance_row = frappe._dict(vehicle="VEH-COST-A", distance_km=100)
        with (
            patch.object(
                frappe,
                "get_list",
                side_effect=[[visible_vehicle], [maintenance_row], [distance_row]],
            ) as get_list,
            patch.object(
                frappe,
                "get_all",
                return_value=[frappe._dict(name="COMPANY-A", default_currency="EUR")],
            ) as get_all,
            patch.object(frappe.db, "get_default", return_value="DZD"),
        ):
            rows = get_data(frappe._dict(company="COMPANY-A"))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["currency"], "EUR")
        self.assertEqual(rows[0]["recorded_cost_before_depreciation"], 160)
        self.assertEqual(rows[0]["total_cost"], 160)
        self.assertEqual(rows[0]["recorded_cost_per_km"], 1.6)
        self.assertEqual(rows[0]["cost_per_km"], 1.6)
        get_all.assert_called_once_with(
            "Company",
            filters={"name": ["in", ["COMPANY-A"]]},
            fields=["name", "default_currency"],
        )
        calls = get_list.call_args_list
        self.assertEqual(calls[0].args[0], "Fleet Vehicle")
        self.assertIn(["docstatus", "=", 1], calls[0].kwargs["filters"])
        self.assertIn(["company", "=", "COMPANY-A"], calls[0].kwargs["filters"])
        for call in calls[1:]:
            self.assertIn(["vehicle", "in", ["VEH-COST-A"]], call.kwargs["filters"])

    def test_fleet_cost_report_uses_frappe_16_aggregate_field_syntax(self):
        # Exercise the real Frappe 16 query parser, not just mocked get_list calls.
        maintenance_rows = frappe.get_list(
            "Maintenance Job Card",
            fields=[
                "vehicle",
                {"SUM": "total_parts_cost", "as": "parts_cost"},
                {"SUM": "total_labour_cost", "as": "labour_cost"},
                {"SUM": "total_other_cost", "as": "other_cost"},
            ],
            filters={"name": "__sotrama_missing_maintenance_job_card__"},
            group_by="vehicle",
            limit=0,
        )
        distance_rows = frappe.get_list(
            "Operational Task",
            fields=["vehicle", {"SUM": "distance_covered", "as": "distance_km"}],
            filters={"name": "__sotrama_missing_operational_task__"},
            group_by="vehicle",
            limit=0,
        )

        self.assertEqual(maintenance_rows, [])
        self.assertEqual(distance_rows, [])

    def test_fleet_cost_report_depreciation_counts_inclusive_single_day_period(self):
        from sotrama.tp.report.fleet_cost_analysis.fleet_cost_analysis import (
            _estimate_depreciation,
        )

        report_date = today()
        vehicle = frappe._dict(
            acquisition_date=report_date,
            acquisition_value=365000,
            depreciation_rate=10,
            salvage_value=0,
        )
        depreciation = _estimate_depreciation(
            vehicle,
            frappe._dict(from_date=report_date, to_date=report_date),
        )

        self.assertEqual(depreciation, 100)

    def test_fleet_cost_report_does_not_depreciate_beyond_salvage_value(self):
        from frappe.utils import add_days

        from sotrama.tp.report.fleet_cost_analysis import fleet_cost_analysis

        acquisition_date = "2020-01-01"
        period_start = add_days(acquisition_date, 3650)
        period_end = add_days(period_start, 364)
        vehicle = frappe._dict(
            acquisition_date=acquisition_date,
            acquisition_value=365000,
            depreciation_rate=10,
            salvage_value=36500,
        )

        with patch.object(fleet_cost_analysis, "today", return_value=period_end):
            depreciation = fleet_cost_analysis._estimate_depreciation(
                vehicle,
                frappe._dict(from_date=period_start, to_date=period_end),
            )

        self.assertEqual(depreciation, 0)

    def test_fleet_cost_report_caps_period_depreciation_at_remaining_basis(self):
        from frappe.utils import add_days

        from sotrama.tp.report.fleet_cost_analysis import fleet_cost_analysis

        acquisition_date = "2020-01-01"
        period_start = add_days(acquisition_date, 3600)
        period_end = add_days(period_start, 364)
        depreciable_value = 328500
        vehicle = frappe._dict(
            acquisition_date=acquisition_date,
            acquisition_value=365000,
            depreciation_rate=10,
            salvage_value=36500,
        )

        with patch.object(fleet_cost_analysis, "today", return_value=period_end):
            depreciation = fleet_cost_analysis._estimate_depreciation(
                vehicle,
                frappe._dict(from_date=period_start, to_date=period_end),
            )

        expected_remaining_basis = depreciable_value - (
            depreciable_value * 0.10 * 3600 / 365
        )
        self.assertAlmostEqual(depreciation, expected_remaining_basis)

    def test_fleet_cost_report_ignores_invalid_depreciation_inputs(self):
        from sotrama.tp.report.fleet_cost_analysis.fleet_cost_analysis import (
            _estimate_depreciation,
        )

        report_date = today()
        base_vehicle = {
            "acquisition_date": add_days(report_date, -365),
            "acquisition_value": 365000,
            "depreciation_rate": 10,
            "salvage_value": 0,
        }
        invalid_vehicles = (
            {**base_vehicle, "acquisition_value": -1},
            {**base_vehicle, "salvage_value": -1},
            {**base_vehicle, "salvage_value": 365001},
            {**base_vehicle, "depreciation_rate": -1},
            {**base_vehicle, "depreciation_rate": 101},
        )
        filters = frappe._dict(from_date=report_date, to_date=report_date)

        for values in invalid_vehicles:
            with self.subTest(values=values):
                self.assertEqual(
                    _estimate_depreciation(frappe._dict(values), filters), 0
                )

    def test_fleet_print_formats_use_the_frappe_16_builder(self):

        formats = (
            ("Maintenance Job Card", "Maintenance Job Card"),
            ("Vehicle Inspection Report", "Vehicle Inspection"),
        )

        def normalized_options(options):
            return [option for option in (options or "").splitlines() if option]

        for name, doctype in formats:
            print_format = frappe.get_doc("Print Format", name)
            self.assertEqual(print_format.doc_type, doctype)
            self.assertTrue(print_format.print_format_builder_beta)
            self.assertFalse(print_format.custom_format)
            self.assertIn(
                print_format.pdf_generator or "",
                {"", "chrome"},
                "Do not pin Builder Beta formats to PlutoPrint or a non-default renderer.",
            )
            layout = json.loads(print_format.format_data)
            self.assertIsInstance(layout, dict)
            self.assertTrue(layout.get("sections"))
            self.assertIn(
                layout.get("page", {}).get("size"), {"A4", "Letter", "Legal", "A3"}
            )
            meta = frappe.get_meta(doctype, cached=False)

            custom_names = set()
            zones = [
                layout.get("header", {}),
                *layout["sections"],
                layout.get("footer", {}),
            ]
            for zone in zones:
                for column in zone.get("columns", []):
                    for field in column.get("fields", []):
                        if field.get("custom"):
                            self.assertTrue(field.get("fieldname"))
                            self.assertNotIn(field["fieldname"], custom_names)
                            custom_names.add(field["fieldname"])
                            continue
                        docfield = meta.get_field(field["fieldname"])
                        self.assertIsNotNone(
                            docfield,
                            f"{name}: unknown field {doctype}.{field['fieldname']}",
                        )
                        self.assertEqual(field.get("fieldtype"), docfield.fieldtype)
                        if docfield.fieldtype == "Select" and docfield.options:
                            self.assertEqual(
                                normalized_options(field.get("options")),
                                normalized_options(docfield.options),
                            )
                        elif docfield.options:
                            self.assertEqual(field.get("options"), docfield.options)
                        if field.get("fieldtype") == "Table":
                            self.assertEqual(docfield.fieldtype, "Table")
                            self.assertEqual(docfield.options, field.get("options"))
                            child_meta = frappe.get_meta(docfield.options, cached=False)
                            for table_column in field.get("table_columns", []):
                                child_field = child_meta.get_field(
                                    table_column["fieldname"]
                                )
                                self.assertIsNotNone(
                                    child_field,
                                    f"{name}: unknown child field {docfield.options}.{table_column['fieldname']}",
                                )
                                self.assertEqual(
                                    table_column.get("fieldtype"), child_field.fieldtype
                                )
                                if (
                                    child_field.fieldtype == "Select"
                                    and child_field.options
                                ):
                                    self.assertEqual(
                                        normalized_options(table_column.get("options")),
                                        normalized_options(child_field.options),
                                    )
                                elif child_field.options:
                                    self.assertEqual(
                                        table_column.get("options"), child_field.options
                                    )

            if doctype == "Maintenance Job Card":
                printed_fields = {
                    field.get("fieldname")
                    for section in layout["sections"]
                    for column in section.get("columns", [])
                    for field in column.get("fields", [])
                }
                self.assertIn("maintenance_schedule", printed_fields)
                self.assertIn("engine_hours_before", printed_fields)
                self.assertIn("engine_hours_after", printed_fields)
                self.assertIn("work_start_time", printed_fields)
                self.assertIn("work_end_time", printed_fields)
                self.assertIn("labour_lines", printed_fields)
                self.assertIn("parts_used", printed_fields)
                self.assertTrue(
                    {
                        "job_nature",
                        "functional_test_result",
                        "other_costs",
                        "technician_signoff_by",
                        "return_to_service_approved_by",
                        "total_parts_cost",
                        "total_cost",
                    }.issubset(printed_fields)
                )
                self.assertFalse(
                    any(
                        field.get("fieldtype") in {"HTML", "Custom HTML"}
                        for section in layout["sections"]
                        for column in section.get("columns", [])
                        for field in column.get("fields", [])
                    )
                )
