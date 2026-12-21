from datetime import date

from odoo.tests import tagged

from .test_cnss import TestCnss as Common


@tagged("post_install", "-at_install")
class TestCnssPayroll(Common):
    """Exécuté seulement si un module de paie (OCA « payroll ») est installé."""

    def test_payslip_import(self):
        if "hr.payslip" not in self.env or "contract_id" not in self.env["hr.payslip"]._fields:
            self.skipTest("Aucun module de paie installé")
        if self.env["ir.module.module"].search_count([("name", "=", "hr_payroll"), ("state", "=", "installed")]):
            self.skipTest("Test écrit pour la paie OCA")
        category = self.env["hr.salary.rule.category"].create({"name": "Brut", "code": "GROSS", "company_id": False})
        rules = self.env["hr.salary.rule"].create([
            {"name": "Brut", "code": "GROSS", "sequence": 1, "category_id": category.id, "company_id": self.company.id,
             "amount_select": "code", "amount_python_compute": "result = contract.wage"},
            {"name": "CNSS salariale", "code": "CNSS", "sequence": 50, "company_id": self.company.id,
             "category_id": self.env["hr.salary.rule.category"].create({"name": "CNSS", "code": "CNSSTN"}).id,
             "amount_select": "code", "amount_python_compute":
             "result = -employee.l10n_tn_cnss_get_amounts(categories.GROSS, payslip.date_to)['employee']"},
        ])
        struct = self.env["hr.payroll.structure"].create({
            "name": "TN", "code": "TN", "company_id": self.company.id, "parent_id": False, "rule_ids": [(6, 0, rules.ids)]})
        contract = self.emp.contract_ids
        contract.struct_id = struct
        slips = self.env["hr.payslip"].create([{
            "name": f"Paie {month}", "employee_id": self.emp.id, "contract_id": contract.id, "struct_id": struct.id,
            "company_id": self.company.id, "date_from": date(2026, month, 1), "date_to": date(2026, month, 28),
        } for month in (7, 8, 9)])
        slips.compute_sheet()
        self.assertEqual(slips[0].line_ids.filtered(lambda l: l.code == "CNSS").total, -96.8)
        for slip in slips:
            slip.action_payslip_done()
        dec = self._declaration()
        self._import(declaration_id=dec.id)  # contrats, puis bascule vers la paie sans doublon
        self._import(declaration_id=dec.id, source="payslip")
        self.assertEqual(dec.base_total, 3000)
        self.assertEqual(set(dec.wage_ids.mapped("source")), {"payslip"})
