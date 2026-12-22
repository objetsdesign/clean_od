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

    def test_taux_2026(self):
        dec = self.env["cnss.simple.declaration"].create({"year": 2026, "quarter": "1"})
        self.assertEqual(dec.social_rate, 26.75)
        self.env["hr.employee"].create({"name": "Test"})
        dec.action_load_employees()
        self.assertTrue(dec.line_ids)
