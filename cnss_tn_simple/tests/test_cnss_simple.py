from types import SimpleNamespace

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestCnssSimple(TransactionCase):
    def test_exemple_t4_2022(self):
        """Chiffres de l'état CNSS T4 2022 : 2 993,334 DT de salaires."""
        Emp = self.env["hr.employee"]
        e1, e2 = Emp.create([{"name": "Mohamed Hamdi"}, {"name": "Ahmed Dhieb"}])
        dec = self.env["cnss.simple.declaration"].create({
            "year": 2022, "quarter": "4", "at_rate": 0.5,
            "line_ids": [(0, 0, {"employee_id": e1.id, "month_1": 173.334, "month_2": 1300, "month_3": 953.333}),
                         (0, 0, {"employee_id": e2.id, "month_1": 133.333, "month_2": 433.334, "month_3": 0})],
        })
        self.assertEqual(dec.social_rate, 25.75)
        self.assertAlmostEqual(dec.base, 2993.334, 3)
        self.assertAlmostEqual(dec.social_amount, 770.784, 3)
        self.assertAlmostEqual(dec.at_amount, 14.967, 3)
        self.assertAlmostEqual(dec.contribution, 785.750, 3)
        self.assertEqual((dec.count_permanent, dec.count_total), (2, 2))
        self.assertEqual(dec.line_ids.mapped("sequence"), [1, 2])
        dec.penalty = 10
        self.assertAlmostEqual(dec.amount_total, 795.750, 3)
        html = self.env["ir.actions.report"]._render_qweb_html("cnss_tn_simple.report_cnss_simple", dec.ids)[0]
        self.assertIn(b"785.750", html)
        self.assertIn(b"MOHAMED HAMDI", html)
        self.assertNotIn("N° CIN".encode(), html)

    def test_horaire(self):
        emp = self.env["hr.employee"].create({"name": "Abir", "cnss_hourly_rate": 4})
        dec = self.env["cnss.simple.declaration"].create({"year": 2026, "quarter": "4"})
        dec.action_load_employees()
        line = dec.line_ids.filtered(lambda l: l.employee_id == emp)
        self.assertEqual((line.hourly_rate, line.total), (4, 0))
        with self.assertRaisesRegex(UserError, "heures non saisies"):
            dec.action_done()
        line.write({"hours_1": 200, "hours_2": 180, "hours_3": 190})
        self.assertEqual((line.month_1, line.month_2, line.month_3, line.total), (800, 720, 760, 2280))
        dec.line_ids.filtered(lambda l: l.total <= 0).unlink()
        dec.at_rate = 0.5
        self.assertAlmostEqual(dec.contribution, dec.base * 0.2725, 3)

    def test_ligne_existante_passe_a_l_heure(self):
        emp = self.env["hr.employee"].create({"name": "Malak"})
        dec = self.env["cnss.simple.declaration"].create({"year": 2026, "quarter": "4", "line_ids": [
            (0, 0, {"employee_id": emp.id, "month_1": 4, "month_2": 4, "month_3": 4})]})
        emp.cnss_hourly_rate = 4
        dec.action_load_employees()
        self.assertEqual((dec.line_ids[0].hourly_rate, dec.line_ids[0].total), (4, 0))

    def test_taux_2026(self):
        dec = self.env["cnss.simple.declaration"].create({"year": 2026, "quarter": "1"})
        self.assertEqual(dec.social_rate, 26.75)
        self.env["hr.employee"].create({"name": "Test"})
        dec.action_load_employees()
        self.assertTrue(dec.line_ids)

    def test_base_cnss_est_le_brut_pas_l_imposable(self):
        class Lines(list):
            def filtered(self, func):
                return Lines(l for l in self if func(l))

            def mapped(self, name):
                return [getattr(l, name) for l in self]

            def __getitem__(self, key):
                res = super().__getitem__(key)
                return Lines(res) if isinstance(key, slice) else res

        def line(code, category, name, total):
            return SimpleNamespace(code=code, category_id=SimpleNamespace(code=category), name=name, total=total)

        def slip(*lines):
            return SimpleNamespace(line_ids=Lines(lines), gross_wage=945.271, basic_wage=666,
                                   _fields={"gross_wage", "basic_wage"})

        dec = self.env["cnss.simple.declaration"].create({"year": 2026, "quarter": "4"})
        taxable = line("GROSS", "GROSS", "Salaire imposable", 945.271)
        for brut in (line("BRUT", "X", "Brut", 1046.580), line("SB", "BRUT", "Brut", 1046.580),
                     line("SB", "X", "Salaire brut", 1046.580)):
            self.assertEqual(dec._payslip_amount(slip(taxable, brut)), 1046.580)
        self.assertEqual(dec._payslip_amount(slip(taxable)), 945.271)
        dec.payslip_basis = "basic"
        self.assertEqual(dec._payslip_amount(slip(taxable)), 666)

    def test_matricule_de_la_fiche_employe(self):
        emp = self.env["hr.employee"].create({"name": "Rim"})
        dec = self.env["cnss.simple.declaration"].create({
            "year": 2026, "quarter": "4", "line_ids": [(0, 0, {"employee_id": emp.id, "month_1": 1})]})
        self.assertFalse(dec.line_ids.cnss_number)
        field = "cnss_number" if "cnss_number" in emp._fields else "cnss_matricule"
        emp.cnss_matricule = "ANCIEN"
        emp[field] = "12345678-90"
        self.assertEqual(dec.line_ids.cnss_number, "12345678-90")
        dec.action_done()
        emp[field] = "99999999-99"
        self.assertEqual(dec.line_ids.cnss_number, "12345678-90")
        dec.action_draft()
        self.assertEqual(dec.line_ids.cnss_number, "99999999-99")
